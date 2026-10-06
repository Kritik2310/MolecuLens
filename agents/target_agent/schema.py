"""Output schema checks for the Biology/TargetAgent JSON report."""
from __future__ import annotations

AGENT_NAME = "Biology/TargetAgent"
STATUSES = {"success", "partial", "failed"}
TOP_KEYS = [
    "agent", "run_id", "objective", "status", "target", "disease", "pathways", "mechanisms",
    "known_ligands_or_drugs", "relationships", "evidence", "uncertainties", "summary", "provenance",
]


def _num01(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and 0.0 <= v <= 1.0


def validate_report(r: dict) -> list[str]:
    """Return a list of problems (empty list = valid)."""
    p: list[str] = []
    for k in TOP_KEYS:
        if k not in r:
            p.append(f"missing key: {k}")
    if p:
        return p
    if r["agent"] != AGENT_NAME:
        p.append("agent name wrong")
    if r["status"] not in STATUSES:
        p.append(f"bad status: {r['status']}")
    for k in ("name", "gene_symbol", "uniprot_id", "pdb_ids", "organism", "target_type", "description"):
        if k not in r["target"]:
            p.append(f"target missing {k}")
    for k in ("name", "description", "associated_targets", "prevalence"):
        if k not in r["disease"]:
            p.append(f"disease missing {k}")
    ev_ids = set()
    for e in r["evidence"]:
        for k in ("id", "claim", "source", "url", "quote", "confidence"):
            if k not in e:
                p.append(f"evidence missing {k}")
        if not _num01(e.get("confidence")):
            p.append(f"evidence {e.get('id')} confidence out of range")
        ev_ids.add(e.get("id"))
    for section in ("pathways", "mechanisms", "known_ligands_or_drugs"):
        for item in r[section]:
            for i in item.get("evidence_ids", []):
                if i not in ev_ids:
                    p.append(f"{section}: unknown evidence id {i}")
    for ligand in r["known_ligands_or_drugs"]:
        if "smiles" not in ligand:
            p.append("known_ligands_or_drugs: missing smiles")
        elif ligand["smiles"] is not None and not isinstance(ligand["smiles"], str):
            p.append("known_ligands_or_drugs: smiles must be a string or null")
    for m in r["mechanisms"]:
        if not _num01(m.get("confidence")):
            p.append("mechanism confidence out of range")
    for rel in r["relationships"]:
        for k in ("subject", "predicate", "object", "source", "confidence"):
            if k not in rel:
                p.append(f"relationship missing {k}")
        if not _num01(rel.get("confidence")):
            p.append("relationship confidence out of range")
    for k in ("sources_used", "retrieved_at"):
        if k not in r["provenance"]:
            p.append(f"provenance missing {k}")
    return p
