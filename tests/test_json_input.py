import json
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import main


class JsonRequestTests(unittest.TestCase):
    def test_target_request_accepts_objective_without_target(self):
        request = main.validate_request({
            "agent": "target",
            "objective": "Profile EGFR for lung cancer",
        })

        self.assertEqual(request["agent"], "target")
        self.assertEqual(request["options"], {})

    def test_literature_request_normalizes_sources(self):
        request = main.validate_request({
            "agent": "literature",
            "gene": " EGFR ",
            "disease": " lung cancer ",
            "options": {"sources": ["PubMed", "europepmc"], "max_papers": 5},
        })

        self.assertEqual(request["gene"], "EGFR")
        self.assertEqual(request["disease"], "lung cancer")
        self.assertEqual(request["options"]["sources"], ["pubmed", "europepmc"])

    def test_fast_must_be_boolean(self):
        with self.assertRaisesRegex(ValueError, "options.fast"):
            main.validate_request({
                "agent": "both",
                "target": "EGFR",
                "disease": "lung cancer",
                "options": {"fast": "yes"},
            })

    def test_both_agents_require_literature_inputs(self):
        with self.assertRaisesRegex(ValueError, "needs 'disease'"):
            main.validate_request({"agent": "both", "target": "EGFR"})

    def test_integrated_request_requires_target_and_disease(self):
        with self.assertRaisesRegex(ValueError, "needs 'target' or 'gene'"):
            main.validate_request({"agent": "integrated", "disease": "lung cancer"})
        with self.assertRaisesRegex(ValueError, "needs 'disease'"):
            main.validate_request({"agent": "integrated", "gene": "EGFR"})

    def test_integrated_pipeline_skips_downstream_agents_when_target_fails(self):
        target_report = {"status": "failed", "run_id": "run-failed"}
        with tempfile.TemporaryDirectory() as output_dir:
            with (
                patch.object(main, "_run_target", return_value=target_report),
                patch.object(main, "_run_literature", return_value={
                    "papers": [],
                    "claims": [],
                    "errors": [],
                }),
            ):
                result = main._run_integrated({
                    "agent": "integrated",
                    "gene": "EGFR",
                    "disease": "lung cancer",
                    "options": {"output_dir": output_dir},
                })
            saved_files = {
                path.name for path in Path(result["output_directory"]).glob("*.json")
            }

        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["target_agent"], target_report)
        self.assertEqual(result["molecule_agent"]["status"], "skipped")
        self.assertEqual(result["prediction_agent"]["status"], "skipped")
        self.assertEqual(result["literature_agent"]["status"], "success")
        self.assertEqual(saved_files, {
                "target_agent.json",
                "molecule_agent.json",
                "prediction_agent.json",
                "literature_agent.json",
                "integrated_pipeline.json",
            })

    def test_integrated_pipeline_hands_off_resolved_target(self):
        target_report = {
            "status": "success",
            "run_id": "run-test",
            "target": {
                "name": "Beta-secretase 1",
                "gene_symbol": "BACE1",
                "uniprot_id": "P56817",
                "target_type": "protein",
            },
            "disease": {"name": "Alzheimer's Disease"},
        }
        molecule_result = {
            "status": "success",
            "candidate_molecules": [{"name": "candidate"}],
        }
        molecule_inputs = []
        prediction_inputs = []
        molecule_module = types.ModuleType("agents.molecule_agent.molecule_agent")
        molecule_module.molecule_agent = lambda data: (
            molecule_inputs.append(data) or molecule_result
        )

        prediction_module = types.ModuleType(
            "agents.prediction_agent.agents.prediction_agent.agent"
        )
        prediction_config = types.ModuleType(
            "agents.prediction_agent.agents.prediction_agent.config"
        )
        prediction_config.SUPPORTED_TARGETS = {"BACE1", "DPP4"}

        class FakePredictionAgent:
            def __init__(self, training_dir):
                self.training_dir = training_dir

            def run(self, input_data):
                prediction_inputs.append(input_data)
                return {"status": "success", "predictions": []}

        prediction_module.PredictionAgent = FakePredictionAgent
        literature_reports = []
        both_started = threading.Barrier(2)

        def target_runner(request):
            both_started.wait(timeout=5)
            return target_report

        def literature_runner(request):
            literature_reports.append(request)
            both_started.wait(timeout=5)
            return {"papers": [], "claims": [], "errors": []}

        with tempfile.TemporaryDirectory() as output_dir:
            with (
                patch.object(main, "_run_target", side_effect=target_runner),
                patch.object(
                    main,
                    "_run_literature",
                    side_effect=literature_runner,
                ),
                patch.dict(
                    sys.modules,
                    {
                        "agents.molecule_agent.molecule_agent": molecule_module,
                        "agents.prediction_agent.agents.prediction_agent.agent": prediction_module,
                        "agents.prediction_agent.agents.prediction_agent.config": prediction_config,
                    },
                ),
            ):
                result = main._run_integrated({
                    "agent": "integrated",
                    "gene": "BACE1",
                    "disease": "Alzheimer's Disease",
                    "options": {"output_dir": output_dir},
                })
            integrated_output_dir = Path(result["output_directory"])
            saved_files = {path.name for path in integrated_output_dir.glob("*.json")}
            molecule_file = (integrated_output_dir / "molecule_agent.json").read_text(
                encoding="utf-8"
            )

        self.assertEqual(result["status"], "success")
        self.assertEqual(result["target_agent"], target_report)
        self.assertEqual(molecule_inputs[0]["target"]["uniprot_id"], "P56817")
        self.assertEqual(molecule_inputs[0]["target"]["gene_symbol"], "BACE1")
        self.assertEqual(molecule_inputs[0]["disease"]["name"], "Alzheimer's Disease")
        self.assertIs(prediction_inputs[0], molecule_result)
        self.assertEqual(literature_reports[0]["gene"], "BACE1")
        self.assertEqual(literature_reports[0]["disease"], "Alzheimer's Disease")
        self.assertEqual(literature_reports[0]["options"]["max_papers"], 8)
        self.assertEqual(
            literature_reports[0]["options"]["output_file"],
            str(Path(result["output_directory"]) / "literature_agent.json"),
        )
        self.assertEqual(result["literature_agent"]["status"], "success")
        self.assertEqual(result["summary"]["candidate_count"], 1)
        self.assertEqual(saved_files, {
                "target_agent.json",
                "molecule_agent.json",
                "prediction_agent.json",
                "literature_agent.json",
                "integrated_pipeline.json",
            })
        self.assertEqual(json.loads(molecule_file), molecule_result)

    def test_integrated_pipeline_marks_literature_warnings_partial(self):
        target_report = {
            "status": "success",
            "run_id": "run-test",
            "target": {
                "name": "Beta-secretase 1",
                "gene_symbol": "BACE1",
                "uniprot_id": "P56817",
                "target_type": "protein",
            },
            "disease": {"name": "Alzheimer's Disease"},
        }
        molecule_module = types.ModuleType("agents.molecule_agent.molecule_agent")
        molecule_module.molecule_agent = lambda data: {
            "status": "success",
            "candidate_molecules": [],
        }

        with tempfile.TemporaryDirectory() as output_dir:
            with (
                patch.object(main, "_run_target", return_value=target_report),
                patch.object(main, "_run_literature", return_value={
                    "papers": [],
                    "claims": [],
                    "errors": [{"node": "search_text_sources", "message": "source unavailable"}],
                }),
                patch.dict(
                    sys.modules,
                    {"agents.molecule_agent.molecule_agent": molecule_module},
                ),
            ):
                result = main._run_integrated({
                    "agent": "integrated",
                    "gene": "BACE1",
                    "disease": "Alzheimer's Disease",
                    "options": {"output_dir": output_dir},
                })

        self.assertEqual(result["literature_agent"]["status"], "partial")
        self.assertEqual(result["status"], "partial")

    def test_rejects_unknown_fields_and_invalid_options(self):
        with self.assertRaisesRegex(ValueError, "Unknown request field"):
            main.validate_request({"agent": "target", "target": "EGFR", "extra": True})
        with self.assertRaisesRegex(ValueError, "positive integer"):
            main.validate_request({
                "agent": "literature",
                "target": "EGFR",
                "disease": "lung cancer",
                "options": {"max_papers": True},
            })
        with self.assertRaisesRegex(ValueError, "only to the Literature Agent"):
            main.validate_request({
                "agent": "target",
                "target": "EGFR",
                "options": {"sources": ["pubmed"]},
            })

    def test_loads_request_from_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "request.json"
            path.write_text(json.dumps({
                "agent": "target",
                "target": "EGFR",
                "disease": "lung cancer",
            }), encoding="utf-8")

            request = main.load_request(str(path))

        self.assertEqual(request["target"], "EGFR")

    def test_run_request_saves_requested_json_result(self):
        with tempfile.TemporaryDirectory() as directory:
            output_file = Path(directory) / "reports" / "result.json"
            with patch.object(main, "_run_target", return_value={"status": "success"}):
                result = main.run_request({
                    "agent": "target",
                    "target": "EGFR",
                    "options": {"output_file": str(output_file)},
                })

            self.assertEqual(json.loads(output_file.read_text(encoding="utf-8")), result)

    def test_fast_target_profile_reduces_limits_and_retries(self):
        from agents.target_agent.config import Config

        config = Config(
            max_papers=10,
            max_ligands=8,
            max_pathways=8,
            max_pdb=10,
            http_timeout=30,
            retries=3,
            retry_backoff=1.5,
        )
        with (
            patch("agents.target_agent.config.Config.from_env", return_value=config),
            patch("agents.target_agent.pipeline.run_target_agent", return_value={"status": "success"}) as run,
        ):
            main._run_target({
                "agent": "target",
                "target": "EGFR",
                "options": {"fast": True},
            })

        self.assertEqual(config.max_papers, 3)
        self.assertEqual(config.max_ligands, 4)
        self.assertEqual(config.max_pathways, 4)
        self.assertEqual(config.http_timeout, 15)
        self.assertEqual(config.retries, 1)
        self.assertEqual(config.retry_backoff, 0.5)
        self.assertEqual(run.call_args.kwargs["cfg"], config)


if __name__ == "__main__":
    unittest.main()
