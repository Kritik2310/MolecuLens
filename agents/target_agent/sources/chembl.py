"""ChEMBL: target record, drug mechanisms, and most potent measured compounds."""
from __future__ import annotations

from typing import Optional

from ..http_client import HttpClient, SourceError

BASE = "https://www.ebi.ac.uk/chembl/api/data"


def _phase(v) -> Optional[float]:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _version(http: HttpClient) -> Optional[str]:
    try:
        return (http.get_json(f"{BASE}/status.json") or {}).get("chembl_db_version")
    except SourceError:
        return None


def find_target(http: HttpClient, uniprot_id: str) -> Optional[dict]:
    data = http.get_json(f"{BASE}/target.json", params={"target_components__accession": uniprot_id, "limit": 10})
    targets = (data or {}).get("targets") or []
    for t in targets:
        if t.get("target_type") == "SINGLE PROTEIN":
            return t
    return targets[0] if targets else None


def ligand_profile(http: HttpClient, uniprot_id: str, max_ligands: int = 8) -> dict:
    out = {"target_id": None, "target_type": None, "mechanisms": [], "ligands": [],
           "active_total": 0, "version": _version(http)}
    tgt = find_target(http, uniprot_id)
    if not tgt:
        return out
    tid = tgt["target_chembl_id"]
    out["target_id"], out["target_type"] = tid, tgt.get("target_type")

    mechs = (http.get_json(f"{BASE}/mechanism.json", params={"target_chembl_id": tid, "limit": 100}) or {}).get("mechanisms") or []
    out["mechanisms"] = [
        {"molecule": m.get("molecule_chembl_id"), "moa": m.get("mechanism_of_action") or "",
         "action": (m.get("action_type") or "").upper()}
        for m in mechs if m.get("molecule_chembl_id")
    ]

    act = http.get_json(
        f"{BASE}/activity.json",
        params={"target_chembl_id": tid, "pchembl_value__gte": 7, "standard_type__in": "IC50,Ki,Kd",
                "order_by": "-pchembl_value", "limit": 20},
    ) or {}
    out["active_total"] = int((act.get("page_meta") or {}).get("total_count") or 0)
    activities = act.get("activities") or []

    mech_ids = list(dict.fromkeys(m["molecule"] for m in out["mechanisms"]))[:30]
    act_ids = list(dict.fromkeys(a["molecule_chembl_id"] for a in activities if a.get("molecule_chembl_id")))
    all_ids = list(dict.fromkeys(mech_ids + act_ids))[:50]
    mols = {}
    if all_ids:
        data = http.get_json(f"{BASE}/molecule.json", params={"molecule_chembl_id__in": ",".join(all_ids), "limit": 50})
        mols = {m["molecule_chembl_id"]: m for m in (data or {}).get("molecules") or [] if m.get("molecule_chembl_id")}

    def mol_info(mid: str) -> dict:
        m = mols.get(mid) or {}
        structures = m.get("molecule_structures") or {}
        return {"name": m.get("pref_name"), "phase": _phase(m.get("max_phase")),
                "inchikey": structures.get("standard_inchi_key"),
                "smiles": structures.get("canonical_smiles")}

    drugs = []
    for mid in mech_ids:
        mech = next(x for x in out["mechanisms"] if x["molecule"] == mid)
        drugs.append({"kind": "drug", "chembl_id": mid, "action": mech["action"], "moa": mech["moa"], **mol_info(mid)})
    drugs.sort(key=lambda d: -(d["phase"] or 0))
    drug_cap = max(1, -(-max_ligands * 3 // 5))
    ligands = drugs[:drug_cap]
    taken = {d["chembl_id"] for d in ligands}
    for a in activities:
        if len(ligands) >= max_ligands:
            break
        mid = a.get("molecule_chembl_id")
        if not mid or mid in taken:
            continue
        taken.add(mid)
        info = mol_info(mid)
        info["name"] = info["name"] or a.get("molecule_pref_name")
        ligands.append({
            "kind": "active", "chembl_id": mid, "action": "", "moa": "",
            "pchembl": a.get("pchembl_value"), "std_type": a.get("standard_type"),
            "std_value": a.get("standard_value"), "std_units": a.get("standard_units"), **info,
        })
    out["ligands"] = ligands
    return out
