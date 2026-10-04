"""CLI:  python -m target_agent --target EGFR --disease "non-small cell lung cancer" """
from __future__ import annotations

import argparse
import json
import sys

from .config import Config
from .pipeline import output_path, run_target_agent


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="target_agent", description="MolecuLens Biology/Target Agent")
    ap.add_argument("--objective", help="Free-text objective, e.g. 'Find small-molecule inhibitors for EGFR in lung cancer'")
    ap.add_argument("--target", help="Protein/target name (skips LLM parsing when given with --disease)")
    ap.add_argument("--gene", help="Official gene symbol, e.g. EGFR")
    ap.add_argument("--disease", help="Disease name")
    ap.add_argument("--run-id")
    ap.add_argument("--out", help="Output directory (default: OUTPUT_DIR or ./outputs)")
    ap.add_argument("--no-cache", action="store_true")
    ap.add_argument("--print", action="store_true", help="Also print the JSON to stdout")
    a = ap.parse_args(argv)
    if not (a.objective or a.target or a.gene):
        ap.error("give --objective, or --target/--gene with --disease")

    cfg = Config.from_env()
    if a.out:
        cfg.output_dir = a.out
    if a.no_cache:
        cfg.use_cache = False
    report = run_target_agent(a.objective, target=a.target, gene=a.gene, disease=a.disease, run_id=a.run_id, cfg=cfg)
    target = report.get("target", {})
    disease = report.get("disease", {})
    saved_path = output_path(
        cfg, report["run_id"],
        target.get("gene_symbol") or target.get("name", ""),
        disease.get("name", ""),
    )
    print(f"status: {report['status']}  ->  {saved_path}", file=sys.stderr)
    for w in report.get("warnings", []):
        print(f"  warning: {w}", file=sys.stderr)
    if a.print:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report["status"] != "failed" else 1


if __name__ == "__main__":
    sys.exit(main())
