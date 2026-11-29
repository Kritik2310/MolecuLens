"""Run MolecuLens agents from a JSON request file or standard input."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any


AGENTS = {"target", "literature", "both", "integrated"}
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


def _run_target(request: dict) -> dict:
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


def _run_integrated(request: dict) -> dict:
    options = request["options"]
    run_dir = _create_integrated_output_dir(options.get("output_dir", "outputs"))
    target_path = run_dir / "target_agent.json"
    target_request = {
        **request,
        "options": {
            **options,
            "output_dir": str(run_dir),
            "output_file": str(target_path),
        },
    }
    literature_request = {
        **request,
        "options": {
            **options,
            "max_papers": options.get("max_papers", 8),
            "output_dir": str(run_dir),
            "output_file": str(run_dir / "literature_agent.json"),
        },
    }

    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="moleculens-agent") as executor:
        target_future = executor.submit(_run_target, target_request)
        literature_future = executor.submit(_run_literature, literature_request)
        target_report = target_future.result()
        literature_data = literature_future.result()

    _save_json(target_report, target_path)
    literature_errors = literature_data.get("errors", [])
    literature_result = {
        **literature_data,
        "status": "partial" if literature_errors else "success",
    }
    _save_json(literature_result, run_dir / "literature_agent.json")
    if target_report.get("status") == "failed":
        result = {
            "agent": "MolecuLensIntegratedPipeline",
            "run_id": target_report.get("run_id"),
            "status": "failed",
            "target_agent": target_report,
            "molecule_agent": {"status": "skipped", "reason": "Target Agent failed."},
            "prediction_agent": {"status": "skipped", "reason": "Target Agent failed."},
            "literature_agent": literature_result,
            "output_directory": str(run_dir),
        }
        for name in ("molecule_agent", "prediction_agent", "literature_agent"):
            if name != "literature_agent":
                _save_json(result[name], run_dir / f"{name}.json")
        _save_json(result, run_dir / "integrated_pipeline.json")
        return result

    from agents.molecule_agent.molecule_agent import molecule_agent

    target = target_report["target"]
    disease = target_report["disease"]
    gene_symbol = target.get("gene_symbol")
    if not gene_symbol:
        raise ValueError("Target Agent did not resolve a gene symbol for the Molecule Agent.")
    molecule_input = {
        "target": {
            "name": target["name"],
            "gene_symbol": gene_symbol,
            "uniprot_id": target["uniprot_id"],
            "target_type": target["target_type"],
        },
        "disease": {"name": disease["name"]},
    }
    molecule_result = molecule_agent(molecule_input)
    _save_json(molecule_result, run_dir / "molecule_agent.json")
    if molecule_result.get("status") != "success":
        raise RuntimeError("Molecule Agent did not complete successfully.")

    from agents.prediction_agent.agents.prediction_agent.agent import PredictionAgent
    from agents.prediction_agent.agents.prediction_agent.config import SUPPORTED_TARGETS

    prediction_target = str(gene_symbol or target["name"]).upper()
    candidates = molecule_result.get("candidate_molecules")
    if not isinstance(candidates, list):
        raise ValueError("Molecule Agent candidate_molecules must be a list.")
    if prediction_target not in SUPPORTED_TARGETS:
        prediction_result = {
            "status": "skipped",
            "reason": (
                f"Prediction Agent does not support {prediction_target}. "
                f"Supported targets: {', '.join(sorted(SUPPORTED_TARGETS))}."
            ),
        }
    elif not candidates:
        prediction_result = {
            "status": "skipped",
            "reason": "Molecule Agent returned no candidates to predict.",
        }
    else:
        training_dir = Path(__file__).resolve().parent / "data" / "sample"
        prediction_result = PredictionAgent(str(training_dir)).run(molecule_result)
    _save_json(prediction_result, run_dir / "prediction_agent.json")

    statuses = {
        target_report.get("status"),
        molecule_result.get("status"),
        prediction_result.get("status"),
        literature_result["status"],
    }
    status = "success" if statuses == {"success"} else "partial"

    result = {
        "agent": "MolecuLensIntegratedPipeline",
        "run_id": target_report.get("run_id"),
        "status": status,
        "target_agent": target_report,
        "molecule_agent": molecule_result,
        "prediction_agent": prediction_result,
        "literature_agent": literature_result,
        "summary": {
            "candidate_count": len(candidates),
            "prediction_count": len(prediction_result.get("predictions", [])),
            "literature_paper_count": len(literature_result.get("papers", [])),
            "literature_claim_count": len(literature_result.get("claims", [])),
        },
        "output_directory": str(run_dir),
    }
    _save_json(result, run_dir / "integrated_pipeline.json")
    return result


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
        print(f"Result saved to: {path}", file=sys.stderr)
    if agent == "integrated":
        print(f"Integrated agent outputs saved to: {result['output_directory']}", file=sys.stderr)
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run a MolecuLens agent using a JSON request file, or '-' for stdin."
    )
    parser.add_argument("request", help="Path to request JSON, or '-' to read from stdin.")
    args = parser.parse_args(argv)

    try:
        request = load_request(args.request)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"Invalid request: {exc}", file=sys.stderr)
        return 2

    result = run_request(request)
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