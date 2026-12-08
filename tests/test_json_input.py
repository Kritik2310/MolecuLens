import importlib
import io
import json
import tempfile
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

    def test_integrated_request_requires_target_but_disease_is_optional(self):
        with self.assertRaisesRegex(ValueError, "needs 'target' or 'gene'"):
            main.validate_request({"agent": "integrated", "disease": "lung cancer"})
        request = main.validate_request({"agent": "integrated", "gene": "EGFR"})
        self.assertIsNone(request.get("disease"))

    def integrated_request(self, output_dir):
        return {"agent": "integrated", "gene": "BACE1", "disease": "Alzheimer's Disease",
                "options": {"output_dir": output_dir}}

    def target_report(self):
        return {
            "status": "success", "run_id": "run-test",
            "target": {"name": "Beta-secretase 1", "gene_symbol": "BACE1",
                       "uniprot_id": "P56817", "target_type": "protein"},
            "disease": {"name": "Alzheimer's Disease"},
        }

    def test_integrated_pipeline_preserves_literature_when_target_fails(self):
        target = {"status": "failed", "run_id": "run-failed"}
        with (
            tempfile.TemporaryDirectory() as output_dir,
            patch.object(main, "_run_literature", return_value={"papers": [{}], "claims": []}),
            patch.object(main, "_run_target", return_value=target),
            patch.object(main, "_evaluate_molecules") as molecule,
            patch.object(main, "_predict_molecules") as predict,
        ):
            result = main.run_request(self.integrated_request(output_dir))
            saved = json.loads((Path(result["output_directory"]) /
                                "integrated_pipeline.json").read_text(encoding="utf-8"))
            self.assertEqual(saved, result)
        self.assertEqual(result["failed_stage"], "target_agent")
        self.assertEqual(result["target_agent"], target)
        self.assertEqual(result["literature_agent"]["status"], "success")
        self.assertEqual(result["molecule_agent"]["status"], "skipped")
        self.assertEqual(result["prediction_agent"]["status"], "skipped")
        molecule.assert_not_called()
        predict.assert_not_called()

    def test_integrated_pipeline_handoffs_and_warning_gate(self):
        stages = []
        papers = [{"paper_id": "PMID:123"}]
        target = self.target_report()
        accepted = {"status": "success", "candidate_molecules": [{"name": "candidate"}]}

        def literature(request):
            stages.append("literature")
            self.assertEqual(request["gene"], "BACE1")
            return {"papers": papers, "claims": [], "errors": []}

        def profile(request, *, literature_report):
            stages.append("target")
            self.assertIs(literature_report["papers"], papers)
            return target

        def evaluate(payload):
            stages.append("molecule")
            self.assertEqual(payload["target"], target["target"])
            self.assertEqual(payload["disease"], target["disease"])
            return {"status": "WARNING", "attempt_count": 2, "molecule_output": accepted}

        def predict(payload, gene):
            stages.append("prediction")
            self.assertIs(payload, accepted)
            self.assertEqual(gene, "BACE1")
            return {"status": "success", "predictions": [{"rank": 1}]}

        with (
            tempfile.TemporaryDirectory() as output_dir,
            patch.object(main, "_run_literature", side_effect=literature),
            patch.object(main, "_run_target", side_effect=profile),
            patch.object(main, "_evaluate_molecules", side_effect=evaluate),
            patch.object(main, "_predict_molecules", side_effect=predict),
            patch("sys.stderr", new_callable=io.StringIO) as terminal,
        ):
            result = main.run_request(self.integrated_request(output_dir))
            files = {path.name for path in Path(result["output_directory"]).glob("*.json")}
        messages = terminal.getvalue()
        expected = [
            "[1/4] Literature Agent: running", "[1/4] Literature Agent: SUCCESS",
            "[2/4] Target Agent: running", "[2/4] Target Agent: SUCCESS",
            "[3/4] Molecule Agent + Feedback: running",
            "[4/4] Prediction Agent: running",
            "[4/4] Prediction Agent: SUCCESS",
        ]
        positions = [messages.index(line) for line in expected]
        self.assertEqual(positions, sorted(positions))
        self.assertEqual(stages, ["literature", "target", "molecule", "prediction"])
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["summary"]["evaluation_attempts"], 2)
        self.assertEqual(result["summary"]["evaluation_status"], "WARNING")
        self.assertEqual(result["summary"]["prediction_count"], 1)
        self.assertEqual(files, {
            "literature_agent.json", "target_agent.json", "molecule_agent.json",
            "molecule_evaluation.json", "prediction_agent.json", "integrated_pipeline.json",
        })

    def test_integrated_pipeline_never_predicts_after_evaluation_failure(self):
        feedback = {"status": "FAIL", "attempt_count": 3, "reason": "Retries exhausted.",
                    "molecule_output": {"status": "success", "candidate_molecules": [{}]}}
        with (
            tempfile.TemporaryDirectory() as output_dir,
            patch.object(main, "_run_literature", return_value={"papers": [{}]}),
            patch.object(main, "_run_target", return_value=self.target_report()),
            patch.object(main, "_evaluate_molecules", return_value=feedback),
            patch.object(main, "_predict_molecules") as predict,
        ):
            result = main.run_request(self.integrated_request(output_dir))
        self.assertEqual(result["failed_stage"], "molecule_evaluation")
        self.assertEqual(result["summary"]["evaluation_attempts"], 3)
        self.assertEqual(result["prediction_agent"]["status"], "skipped")
        predict.assert_not_called()

    def test_literature_unavailability_yields_partial_run(self):
        with (
            tempfile.TemporaryDirectory() as output_dir,
            patch.object(main, "_run_literature", side_effect=KeyError("GROQ_API_KEY")),
            patch.object(main, "_run_target", return_value=self.target_report()) as target,
            patch.object(main, "_evaluate_molecules", return_value={
                "status": "PASS", "molecule_output": {"status": "success", "candidate_molecules": [{}]},
            }),
            patch.object(main, "_predict_molecules", return_value={"status": "success"}),
        ):
            result = main.run_request(self.integrated_request(output_dir))
        self.assertEqual(result["literature_agent"]["status"], "failed")
        self.assertEqual(result["status"], "partial")
        self.assertIsNone(target.call_args.kwargs["literature_report"])

    def test_bace1_with_real_feedback_and_prediction_on_fixtures(self):
        target = self.target_report()
        retrieval = importlib.import_module("agents.molecule_agent.molecule_agent")
        # Synthetic assay row exercises both real components, not biological validity.
        candidate = {
            "name": "Test candidate", "chembl_id": "CHEMBL1", "smiles": "CCOc1ccccc1",
            "source": "ChEMBL",
            "activity_records": [{"target_chembl_id": "CHEMBL4822", "standard_type": "IC50",
                                  "standard_value": 100, "standard_units": "nM",
                                  "assay_chembl_id": "CHEMBL2"}],
        }
        accepted = {"status": "success", "run_id": "fixture-bace1",
                    "target": {**target["target"], "chembl_target_id": "CHEMBL4822"},
                    "disease": target["disease"], "candidate_molecules": [candidate]}
        with (
            tempfile.TemporaryDirectory() as output_dir,
            patch.object(main, "_run_literature", return_value={"papers": [{"paper_id": "fixture"}]}),
            patch.object(main, "_run_target", return_value=target),
            patch.object(retrieval, "molecule_agent", return_value=accepted) as retrieve,
            patch.object(retrieval, "OUTPUT_DIR", Path(output_dir)),
        ):
            result = main.run_request(self.integrated_request(output_dir))
        retrieve.assert_called_once()
        self.assertEqual(result["status"], "success", result.get("failed_stage"))
        self.assertIn(result["summary"]["evaluation_status"], ("PASS", "WARNING"))
        self.assertEqual(result["summary"]["prediction_count"], 1)

    def test_prediction_skips_unsupported_target_or_empty_list(self):
        self.assertEqual(main._predict_molecules({"candidate_molecules": [{}]}, "EGFR")["status"], "skipped")
        self.assertEqual(main._predict_molecules({"candidate_molecules": []}, "BACE1")["status"], "skipped")

    def test_target_imports_only_supported_claims_with_a_verbatim_quote(self):
        from agents.target_agent.evidence import EvidenceStore
        from agents.target_agent.literature import import_verified_claims

        quote = "The cited abstract describes a measured change."
        supported = {"paper_id": "PMID:123", "verification_status": "supported",
                     "text": "A measured change was reported.", "quote": quote}
        report = {
            "papers": [{"paper_id": "PMID:123", "pmid": "123", "abstract": quote}],
            "claims": [supported,
                       {**supported, "text": "Wrong paper", "paper_id": "PMID:456"},
                       {**supported, "text": "Wrong quote", "quote": "This is absent from the abstract."},
                       {**supported, "text": "Wrong verdict", "verification_status": "uncertain"}],
        }
        store = EvidenceStore()
        n, ids = import_verified_claims(report, store, max_papers=3)
        self.assertEqual((n, len(ids)), (1, 1))
        self.assertEqual(store.all()[0]["source"], "PubMed:123")

    def test_cli_target_default_prints_only_the_result_path(self):
        report = {"status": "success", "output_directory": "outputs/integrated/run-demo"}
        with (
            patch.object(main, "run_request", return_value=report) as run,
            patch("sys.stdout", new_callable=io.StringIO) as output,
        ):
            self.assertEqual(main.main(["--target", "BACE1"]), 0)
        request = run.call_args.args[0]
        self.assertEqual(request["target"], "BACE1")
        self.assertIsNone(request["disease"])
        self.assertEqual(output.getvalue().splitlines(), [
            f"Result: {Path(report['output_directory'], 'integrated_pipeline.json').resolve()}"
        ])

    def test_cli_custom_target_and_json_opt_in(self):
        report = {"status": "partial", "output_directory": "outputs/integrated/run-demo"}
        with (
            patch.object(main, "run_request", return_value=report) as run,
            patch("sys.stdout", new_callable=io.StringIO) as output,
            patch("sys.stderr", new_callable=io.StringIO) as terminal,
        ):
            self.assertEqual(main.main(["--target", "EGFR", "--disease", "lung cancer", "--json"]), 0)
        self.assertEqual(run.call_args.args[0]["target"], "EGFR")
        self.assertEqual(run.call_args.args[0]["disease"], "lung cancer")
        self.assertEqual(json.loads(output.getvalue()), report)
        self.assertIn("integrated_pipeline.json", terminal.getvalue())

    def test_cli_target_only_reaches_literature_and_downstream(self):
        target_report = self.target_report()
        target_report.update(disease={"name": ""})
        with (
            tempfile.TemporaryDirectory() as output_dir,
            patch.object(main, "_create_integrated_output_dir", return_value=Path(output_dir)),
            patch.object(main, "_run_literature", return_value={"papers": [{}]}) as literature,
            patch.object(main, "_run_target", return_value=target_report) as target,
            patch.object(main, "_evaluate_molecules", return_value={
                "status": "PASS",
                "molecule_output": {"status": "success", "candidate_molecules": [{}]},
            }) as molecule,
            patch.object(main, "_predict_molecules", return_value={"status": "skipped"}),
            patch("sys.stdout", new_callable=io.StringIO),
            patch("sys.stderr", new_callable=io.StringIO),
        ):
            self.assertEqual(main.main(["--target", "EGFR"]), 0)
            self.assertTrue((Path(output_dir) / "integrated_pipeline.json").exists())
        self.assertEqual(literature.call_args.args[0]["target"], "EGFR")
        self.assertIsNone(literature.call_args.args[0]["disease"])
        self.assertIsNone(target.call_args.args[0]["disease"])
        self.assertEqual(molecule.call_args.args[0]["disease"]["name"], "Not specified")
        self.assertEqual(main._literature_query("EGFR"), '"EGFR"')
        self.assertEqual(main._literature_query("EGFR", "lung cancer"), '"EGFR" "lung cancer"')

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
