"""Live run: ChEMBL (main) + PubMed + Europe PMC, with a Groq LLM.
Usage:  python run_live.py "TARGET NAME" "DISEASE NAME" [chembl,pubmed,europepmc]
Env:    GROQ_API_KEY (required), GROQ_MODEL (optional), NCBI_EMAIL (recommended), NCBI_API_KEY (optional)
"""
import json
import os
import sys

from groq import Groq

if __package__:
    from . import build_literature_graph
    from .tools import search_chembl, search_europepmc, search_pubmed
else:
    from literature_agent import build_literature_graph
    from tools import search_chembl, search_europepmc, search_pubmed


PREFERRED = ["llama-3.3-70b", "gpt-oss-120b", "llama-3.1-70b", "llama-3.1-8b-instant", "gpt-oss-20b", "llama"]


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
    target = sys.argv[1] if len(sys.argv) > 1 else "TARGET"
    disease = sys.argv[2] if len(sys.argv) > 2 else "DISEASE"
    sources = sys.argv[3].split(",") if len(sys.argv) > 3 else ["chembl", "pubmed", "europepmc"]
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
    with open("live_output.json", "w") as f:
        json.dump({"chembl": out.get("chembl"), "papers": out["papers"], "claims": out["claims"],
                   "errors": out.get("errors", [])}, f, indent=2)
    print("Full output saved to live_output.json")
    for c in out["claims"][:3]:
        print(json.dumps(c, indent=2))