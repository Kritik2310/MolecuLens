"""LLM synthesis step. The LLM proposes text; code validates ids and computes all confidences."""
from __future__ import annotations

import json

from . import prompts
from .evidence import EvidenceStore
from .util import as_list, as_str, truncate_sentences

ALLOWED_PREDICATES = {
    "associated_with", "inhibits", "activates", "binds", "regulates", "participates_in",
    "overexpressed_in", "upstream_of", "downstream_of",
}
MAX_EVIDENCE_IN_PROMPT = 60


def _valid_ids(raw, store: EvidenceStore) -> list[str]:
    ids = [as_str(i) for i in as_list(raw)]
    return list(dict.fromkeys(i for i in ids if store.has(i)))


def build_payload(store: EvidenceStore, target: dict, disease: dict, pathways: list[dict]) -> dict:
    items = sorted(store.all(), key=lambda i: (i["_study_type"] != "curated_database", -i["confidence"]))
    return {
        "target": {k: target.get(k) for k in ("name", "gene_symbol", "uniprot_id", "organism")},
        "disease": {"name": disease.get("name")},
        "pathways": [{"id": p["id"], "name": p["name"]} for p in pathways],
        "evidence": [
            {"id": i["id"], "source": i["source"], "type": i["_study_type"],
             "claim": truncate_sentences(i["claim"], 220)}
            for i in items[:MAX_EVIDENCE_IN_PROMPT]
        ],
    }


def synthesize(llm, store: EvidenceStore, target: dict, disease: dict, pathways: list[dict]) -> dict:
    """Return validated synthesis. Raises LLMError if the LLM cannot produce JSON."""
    out = llm.complete_json(prompts.SYNTH_SYSTEM, json.dumps(build_payload(store, target, disease, pathways)),
                            max_tokens=2500)
    result = {"mechanisms": [], "pathway_roles": {}, "relationships": [], "uncertainties": [], "summary": ""}

    for m in as_list(out.get("mechanisms"))[:5]:
        if isinstance(m, dict) and as_str(m.get("mechanism")):
            ids = _valid_ids(m.get("evidence_ids"), store)
            if ids:  # no valid evidence -> dropped
                result["mechanisms"].append({"mechanism": as_str(m["mechanism"]), "evidence_ids": ids})

    known = {p["id"] for p in pathways}
    for r in as_list(out.get("pathway_roles")):
        if isinstance(r, dict) and as_str(r.get("pathway_id")) in known and as_str(r.get("role")):
            ids = _valid_ids(r.get("evidence_ids"), store)
            if ids:
                result["pathway_roles"][as_str(r["pathway_id"])] = (as_str(r["role"]), ids)

    for r in as_list(out.get("relationships"))[:8]:
        if not isinstance(r, dict):
            continue
        pred = as_str(r.get("predicate")).lower().replace(" ", "_")
        s, o = as_str(r.get("subject")), as_str(r.get("object"))
        ids = _valid_ids(r.get("evidence_ids"), store)
        if pred in ALLOWED_PREDICATES and s and o and ids:
            result["relationships"].append({"subject": s, "predicate": pred, "object": o, "evidence_ids": ids})

    result["uncertainties"] = [as_str(u) for u in as_list(out.get("uncertainties"))[:4] if as_str(u)]
    result["summary"] = as_str(out.get("summary"))
    return result
