"""Live run: ChEMBL (main) + PubMed + Europe PMC, with a Groq LLM.
Usage:  python run_live.py "TARGET NAME" "DISEASE NAME" [chembl,pubmed,europepmc]
Env:    GROQ_API_KEY (required), GROQ_MODEL (optional), NCBI_EMAIL (recommended), NCBI_API_KEY (optional)
"""
import argparse
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

from groq import Groq
from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(Path(__file__).resolve().parent / ".env", override=True)

if __package__:
    from . import build_literature_graph
    from .tools import search_chembl, search_europepmc, search_pubmed
else:
    from literature_agent import build_literature_graph
    from tools import search_chembl, search_europepmc, search_pubmed


PREFERRED = ["llama-3.3-70b", "gpt-oss-120b", "llama-3.1-70b", "llama-3.1-8b-instant", "gpt-oss-20b", "llama"]


def default_output_path(target: str, disease: str, output_dir: Path | str | None = None) -> Path:
    output_dir = Path(output_dir) if output_dir is not None else PROJECT_ROOT / "outputs"
    date_prefix = f"run_{datetime.now(timezone.utc):%Y_%m_%d}_"
    existing = output_dir.glob(f"{date_prefix}*_literature_agent_*.json")
    run_number = sum(1 for _ in existing) + 1
    query = re.sub(r"[^a-z0-9]+", "_", f"{target}_{disease}".lower()).strip("_")
    query = query[:80].rstrip("_") or "unspecified_query"
    return output_dir / f"{date_prefix}{run_number:03d}_literature_agent_{query}.json"


def pick_model(client) -> str:
    """Choose a model your key can actually use, from Groq's live model list."""
    ids = [m.id for m in client.models.list().data]
    for want in PREFERRED:
        for i in ids:
            if want in i:
                return i
    raise SystemExit("No suitable chat model found. Available models: " + ", ".join(ids))


def make_llm():
    client = Groq(api_key=os.environ["GROQ_API_KEY"], max_retries=3)
    model = os.getenv("GROQ_MODEL") or pick_model(client)
    print("Using Groq model:", model)

    def llm_json(prompt: str) -> dict:
        resp = client.chat.completions.create(
            model=model, temperature=0, response_format={"type": "json_object"},
            messages=[{"role": "system", "content": "You extract facts from text. Reply with JSON only."},
                      {"role": "user", "content": prompt}])
        return json.loads(resp.choices[0].message.content)
    return llm_json


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run the MolecuLens literature agent.")
    parser.add_argument("target", nargs="?", default="TARGET")
    parser.add_argument("disease", nargs="?", default="DISEASE")
    parser.add_argument("sources", nargs="?", default="chembl,pubmed,europepmc")
    parser.add_argument("--out", type=Path,
                        help="JSON output file (default: dated, query-labeled file under outputs/)")
    args = parser.parse_args()
    target, disease = args.target, args.disease
    output_path = args.out or default_output_path(target, disease)
    sources = args.sources.split(",")
    email, ncbi_key = os.getenv("NCBI_EMAIL", ""), os.getenv("NCBI_API_KEY", "")

    graph = build_literature_graph(
        make_llm(),
        text_searchers={
            "pubmed": lambda q, n: search_pubmed(q, n, email, ncbi_key),
            "europepmc": lambda q, n: search_europepmc(q, n),
        },
        chembl_search=lambda name, n: search_chembl(name, n, email=email, api_key=ncbi_key),
    )
    out = graph.invoke({
        "spec": {"disease": disease, "target_name": target, "objective": "inhibitors"},
        "strategy": {"max_papers": 8, "sources": sources},
    })

    print("ChEMBL summary:", json.dumps(out.get("chembl"), indent=2))
    print(f"{len(out['papers'])} papers, {len(out['claims'])} claims, {len(out.get('errors', []))} errors")
    for t in out.get("trace", []):
        print("trace:", t)
    for e in out.get("errors", []):
        print("error:", e)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as f:
        json.dump({"chembl": out.get("chembl"), "papers": out["papers"], "claims": out["claims"],
                   "errors": out.get("errors", [])}, f, indent=2)
    print(f"Full output saved to {output_path}")
    for c in out["claims"][:3]:
        print(json.dumps(c, indent=2))