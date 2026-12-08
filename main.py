"""Run MolecuLens agents from a JSON request file or standard input."""
from __future__ import annotations

import argparse
import json
import os
import sys
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime
from pathlib import Path
from typing import Any


AGENTS = {"target", "literature", "both", "integrated"}
DEMO_DISEASES = {"BACE1": "Alzheimer's Disease", "DPP4": "Type 2 Diabetes"}
SOURCES = {"chembl", "pubmed", "europepmc"}
REQUEST_KEYS = {"agent", "target", "gene", "disease", "objective", "options"}
OPTION_KEYS = {"run_id", "output_dir", "output_file", "no_cache", "sources", "max_papers", "fast"}


def validate_request(request: Any) -> dict:
    """Validate and normalize a JSON request before starting any agent."""
    if not isinstance(request, dict):
        raise ValueError("The request must be a JSON object.")

    unknown = set(request) - REQUEST_KEYS
    if unknown:
        raise ValueError(f"Unknown request field(s): {', '.join(sorted(unknown))}.")

    agent = request.get("agent")
    if not isinstance(agent, str) or agent not in AGENTS:
        raise ValueError("'agent' must be 'target', 'literature', 'both', or 'integrated'.")

    normalized = dict(request)
    for key in ("target", "gene", "disease", "objective"):
        value = request.get(key)
        if value is not None and not isinstance(value, str):
            raise ValueError(f"'{key}' must be a string.")
        if isinstance(value, str):
            normalized[key] = value.strip() or None

    options = request.get("options", {})
    if not isinstance(options, dict):
        raise ValueError("'options' must be a JSON object.")
    unknown_options = set(options) - OPTION_KEYS
    if unknown_options:
        raise ValueError(f"Unknown option(s): {', '.join(sorted(unknown_options))}.")
    options = dict(options)

    for key in ("run_id", "output_dir", "output_file"):
        value = options.get(key)
        if value is not None and (not isinstance(value, str) or not value.strip()):
            raise ValueError(f"options.{key} must be a non-empty string.")
        if isinstance(value, str):
            options[key] = value.strip()

    if "no_cache" in options and not isinstance(options["no_cache"], bool):
        raise ValueError("options.no_cache must be true or false.")
    if "fast" in options and not isinstance(options["fast"], bool):
        raise ValueError("options.fast must be true or false.")
    if "no_cache" in options and agent == "literature":
        raise ValueError("options.no_cache applies only to the Target Agent.")
    if agent == "literature" and "run_id" in options:
        raise ValueError("options.run_id applies only to the Target Agent.")
    if agent == "target" and ({"sources", "max_papers"} & options.keys()):
        raise ValueError("options.sources and options.max_papers apply only to the Literature Agent.")

    if "max_papers" in options:
        value = options["max_papers"]
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            raise ValueError("options.max_papers must be a positive integer.")

    if "sources" in options:
        sources = options["sources"]
        if (not isinstance(sources, list) or not sources
                or any(not isinstance(source, str) for source in sources)):
            raise ValueError("options.sources must be a non-empty array of source names.")
        sources = [source.strip().lower() for source in sources]
        invalid_sources = set(sources) - SOURCES
        if invalid_sources:
            raise ValueError(
                f"Unsupported source(s): {', '.join(sorted(invalid_sources))}. "
                f"Choose from: {', '.join(sorted(SOURCES))}."
            )
        options["sources"] = list(dict.fromkeys(sources))

    has_target = bool(normalized.get("target") or normalized.get("gene"))
    if agent == "target" and not (has_target or normalized.get("objective")):
        raise ValueError("The Target Agent needs 'target', 'gene', or 'objective'.")
    if agent == "literature" and not has_target:
        raise ValueError("The Literature Agent needs 'target' or 'gene'.")
    if agent in {"literature", "both", "integrated"} and not normalized.get("disease"):
        raise ValueError("The Literature Agent needs 'disease'.")
    if agent == "both" and not has_target:
        raise ValueError("Both agents need 'target' or 'gene'.")
    if agent == "integrated" and not has_target:
        raise ValueError("The integrated pipeline needs 'target' or 'gene'.")

    normalized["options"] = options
    return normalized


def load_request(path: str) -> dict:
    if path == "-":
        data = json.load(sys.stdin)
    else:
        with Path(path).open(encoding="utf-8") as request_file:
            data = json.load(request_file)
    return validate_request(data)


def _run_target(request: dict, *, literature_report: dict | None = None) -> dict:
    from agents.target_agent.config import Config
    from agents.target_agent.pipeline import run_target_agent

    options = request["options"]
    config = Config.from_env()
    if options.get("output_dir"):
        config.output_dir = options["output_dir"]
    if options.get("no_cache"):
        config.use_cache = False
    if options.get("fast"):
        config.max_papers = min(config.max_papers, options.get("max_papers", 3), 3)
        config.max_ligands = min(config.max_ligands, 4)
        config.max_pathways = min(config.max_pathways, 4)
        config.max_pdb = min(config.max_pdb, 5)
        config.http_timeout = min(config.http_timeout, 15.0)
        config.retries = min(config.retries, 1)
        config.retry_backoff = min(config.retry_backoff, 0.5)

    return run_target_agent(
        request.get("objective"),
        target=request.get("target"),
        gene=request.get("gene"),
        disease=request.get("disease"),
        run_id=options.get("run_id"),
        cfg=config,
        write=not options.get("output_file"),
        **({"literature_report": literature_report} if literature_report is not None else {}),
    )


def _run_literature(request: dict) -> dict:
    from agents.literature_agent.run_live import (
        PROJECT_ROOT,
        build_literature_graph,
        default_output_path,
        make_llm,
    )
    from agents.literature_agent.tools import search_chembl, search_europepmc, search_pubmed
    import os

    options = request["options"]
    target = request.get("target") or request.get("gene")
    disease = request["disease"]
    output_dir = options.get("output_dir")
    output_path = None
    if not options.get("output_file"):
        output_path = default_output_path(target, disease, output_dir or PROJECT_ROOT / "outputs")

    email, ncbi_key = os.getenv("NCBI_EMAIL", ""), os.getenv("NCBI_API_KEY", "")
    fast = options.get("fast", False)
    queries = [f'"{target}" "{disease}"'] if fast else None
    sources = options.get("sources", ["europepmc"] if fast else ["chembl", "pubmed", "europepmc"])
    max_papers = options.get("max_papers", 3 if fast else 8)
    if fast:
        max_papers = min(max_papers, 3)
    graph = build_literature_graph(
        make_llm(),
        text_searchers={
            "pubmed": lambda query, limit: search_pubmed(query, limit, email, ncbi_key),
            "europepmc": lambda query, limit: search_europepmc(query, limit),
        },
        chembl_search=lambda name, limit: search_chembl(
            name, limit, email=email, api_key=ncbi_key
        ),
    )
    result = graph.invoke({
        "spec": {
            "disease": disease,
            "target_name": target,
            "objective": request.get("objective") or "inhibitors",
        },
        "strategy": {
            "max_papers": max_papers,
            "sources": sources,
        },
        **({"plan": {"literature_queries": queries}} if queries else {}),
    })
    report = {
        "chembl": result.get("chembl"),
        "papers": result["papers"],
        "claims": result["claims"],
        "errors": result.get("errors", []),
    }

    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def _create_integrated_output_dir(output_dir: str | Path) -> Path:
    parent = Path(output_dir) / "integrated"
    parent.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().astimezone().strftime("run_%Y-%m-%d_%H-%M-%S-%f")
    run_dir = parent / timestamp
    suffix = 1
    while True:
        try:
            run_dir.mkdir()
            return run_dir
        except FileExistsError:
            run_dir = parent / f"{timestamp}_{suffix}"
            suffix += 1


def _save_json(data: dict, path: Path) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def _quiet_call(fn, *args, **kwargs):
    # Integrated runs show stage progress instead of dumping individual agent logs.
    with open(os.devnull, "w", encoding="utf-8") as sink, redirect_stdout(sink), redirect_stderr(sink):
        return fn(*args, **kwargs)


def _evaluate_molecules(molecule_input: dict) -> dict:
    from agents.molecule_agent.feedback_evaluator import run_with_feedback

    return _quiet_call(run_with_feedback, molecule_input)


def _predict_molecules(molecule_result: dict, gene_symbol: str) -> dict:
    from agents.prediction_agent.agents.prediction_agent.config import SUPPORTED_TARGETS

    prediction_target = gene_symbol.upper()
    if prediction_target not in SUPPORTED_TARGETS:
        return {"status": "skipped", "reason": (
            f"Prediction Agent does not support {prediction_target}. "
            f"Supported targets: {', '.join(sorted(SUPPORTED_TARGETS))}."
        )}
    if not molecule_result["candidate_molecules"]:
        return {"status": "skipped", "reason": "Molecule Agent returned no candidates."}

    from agents.prediction_agent.agents.prediction_agent.agent import PredictionAgent

    training_dir = Path(__file__).resolve().parent / "data" / "sample"
    return _quiet_call(lambda: PredictionAgent(str(training_dir)).run(molecule_result))


def _run_integrated(request: dict) -> dict:
    options = request["options"]
    run_dir = _create_integrated_output_dir(options.get("output_dir", "outputs"))
    result = {
        "agent": "MolecuLensIntegratedPipeline",
        "run_id": options.get("run_id") or run_dir.name,
        "output_directory": str(run_dir),
    }

    def stage_request(name):
        return {**request, "options": {
            **options, "output_dir": str(run_dir),
            "output_file": str(run_dir / f"{name}.json"),
        }}

    labels = {
        "literature_agent": "[1/4] Literature Agent",
        "target_agent": "[2/4] Target Agent",
        "molecule_agent": "[3/4] Molecule Agent + Feedback",
        "prediction_agent": "[4/4] Prediction Agent",
    }

    def progress(name, message):
        print(f"{labels[name]}: {message}", file=sys.stderr, flush=True)

    def record(name, report):
        result[name] = report
        _save_json(report, run_dir / f"{name}.json")
        if name in labels:
            progress(name, str(report.get("status", "unknown")).upper())

    def finish(failed_stage=None):
        for name in ("literature_agent", "target_agent", "molecule_agent", "prediction_agent"):
            if name not in result:
                record(name, {"status": "skipped", "reason": f"Stopped at {failed_stage}."})
        molecule = result["molecule_agent"]
        prediction = result["prediction_agent"]
        literature = result["literature_agent"]
        evaluation = result.get("molecule_evaluation", {})
        result["summary"] = {
            "candidate_count": len(molecule.get("candidate_molecules", [])),
            "prediction_count": len(prediction.get("predictions", [])),
            "literature_paper_count": len(literature.get("papers", [])),
            "literature_claim_count": len(literature.get("claims", [])),
            "evaluation_status": evaluation.get("status"),
            "evaluation_attempts": evaluation.get("attempt_count", 0),
        }
        if failed_stage:
            result.update(status="failed", failed_stage=failed_stage)
        elif all(result[name]["status"] == "success" for name in (
            "literature_agent", "target_agent", "molecule_agent", "prediction_agent"
        )):
            result["status"] = "success"
        else:
            result["status"] = "partial"
        _save_json(result, run_dir / "integrated_pipeline.json")
        return result

    # Literature uses the requested target and disease; Target still resolves canonical IDs.
    progress("literature_agent", "running")
    try:
        lit = _quiet_call(_run_literature, stage_request("literature_agent"))
        lit = {**lit, "status": "partial" if lit.get("errors") or not lit.get("papers") else "success"}
    except (Exception, SystemExit) as exc:
        # Do not copy provider exceptions into reports; they can contain credentials or URLs.
        lit = {"status": "failed", "papers": [], "claims": [],
               "errors": [{"node": "literature_agent",
                           "message": f"Literature unavailable ({type(exc).__name__}). "
                                      "Check dependencies, GROQ_API_KEY, and source connectivity."}]}
    record("literature_agent", lit)

    progress("target_agent", "running")
    try:
        target_report = _quiet_call(
            _run_target, stage_request("target_agent"), literature_report=lit if lit.get("papers") else None,
        )
    except Exception as exc:
        target_report = {"status": "failed",
                         "reason": f"Target Agent could not complete ({type(exc).__name__})."}
    record("target_agent", target_report)
    result["run_id"] = target_report.get("run_id") or result["run_id"]
    if target_report.get("status") not in ("success", "partial"):
        return finish("target_agent")

    target, disease = target_report.get("target") or {}, target_report.get("disease") or {}
    keys = ("name", "gene_symbol", "uniprot_id", "target_type")
    if not all(target.get(key) for key in keys) or not disease.get("name"):
        record("molecule_agent", {"status": "failed", "reason": "Incomplete Target Agent handoff."})
        return finish("molecule_agent")
    molecule_input = {
        "target": {key: target[key] for key in keys},
        "disease": {"name": disease["name"]},
    }

    progress("molecule_agent", "running")
    try:
        feedback = _evaluate_molecules(molecule_input)
    except Exception as exc:
        feedback = {"status": "FAIL", "attempt_count": 0,
                    "reason": f"Molecule Agent or evaluator could not complete ({type(exc).__name__})."}
    record("molecule_evaluation", {key: feedback.get(key) for key in (
        "cycle_id", "status", "reason", "attempt_count", "evaluation", "feedback",
    )})
    molecule_result = feedback.get("molecule_output") or {}
    if (feedback.get("status") not in ("PASS", "WARNING")
            or molecule_result.get("status") != "success"
            or not isinstance(molecule_result.get("candidate_molecules"), list)):
        record("molecule_agent", {**molecule_result, "status": "failed",
                                  "reason": feedback.get("reason") or "Invalid evaluator output."})
        return finish("molecule_evaluation")
    record("molecule_agent", molecule_result)

    if molecule_result["candidate_molecules"]:
        progress("prediction_agent", "running")
    try:
        prediction = _predict_molecules(molecule_result, target["gene_symbol"])
    except Exception as exc:
        prediction = {"status": "failed",
                      "reason": f"Prediction Agent could not complete ({type(exc).__name__})."}
    record("prediction_agent", prediction)
    return finish("prediction_agent" if prediction.get("status") in {"failed", "error"} else None)


def run_request(request: dict) -> dict:
    request = validate_request(request)
    agent = request["agent"]
    if agent == "target":
        result = _run_target(request)
    elif agent == "literature":
        result = _run_literature(request)
    elif agent == "integrated":
        result = _run_integrated(request)
    else:
        result = {
            "target": _run_target(request),
            "literature": _run_literature(request),
        }

    output_file = request["options"].get("output_file")
    if output_file:
        path = Path(output_file)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
        if agent != "integrated":
            print(f"Result saved to: {path}", file=sys.stderr)
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run MolecuLens with --target, a JSON request file, or stdin.",
    )
    parser.add_argument("request", nargs="?", help="Path to request JSON, or '-' to read stdin.")
    parser.add_argument("--target", help="Target name or gene symbol for the integrated pipeline.")
    parser.add_argument("--disease", help="Disease for --target (defaults for BACE1 and DPP4).")
    parser.add_argument("--json", action="store_true", help="Also print the full result JSON.")
    args = parser.parse_args(argv)
    if (args.request is None) == (args.target is None):
        parser.error("Provide either a JSON request or --target, not both.")
    if args.disease is not None and args.target is None:
        parser.error("--disease requires --target.")

    try:
        if args.target is not None:
            target = args.target.strip()
            if not target:
                raise ValueError("--target cannot be empty.")
            demo_name = target.upper()
            disease = (args.disease or DEMO_DISEASES.get(demo_name) or "").strip()
            if not disease:
                raise ValueError("--disease is required for targets other than BACE1 and DPP4.")
            request = validate_request({
                "agent": "integrated", "target": demo_name if demo_name in DEMO_DISEASES else target,
                "disease": disease, "options": {"fast": True},
            })
        else:
            request = load_request(args.request)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"Invalid request: {exc}", file=sys.stderr)
        return 2

    result = run_request(request)
    if request["agent"] == "integrated":
        report = (Path(result["output_directory"]) / "integrated_pipeline.json").resolve()
        print(f"Result: {report}", file=sys.stderr if args.json else sys.stdout, flush=True)
    if request["agent"] != "integrated" or args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    target_result = result if request["agent"] == "target" else result.get(
        "target_agent" if request["agent"] == "integrated" else "target"
    )
    if target_result and target_result.get("status") == "failed":
        return 1
    if request["agent"] == "integrated" and result.get("status") == "failed":
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())