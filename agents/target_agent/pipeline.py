"""MolecuLens Biology/Target Agent: resolve a target, gather evidence, and write the JSON report."""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from . import literature, synthesis
from .config import Config
from .evidence import EvidenceStore, noisy_or
from .http_client import HttpClient, SourceError
from .llm import GroqClient, LLMError
from .schema import AGENT_NAME, validate_report
from .sources import chembl, kegg, opentargets, pubchem, uniprot
from .util import as_str, name_overlap, truncate_sentences
from . import prompts

DB_CONF = 0.90
ACTION_PREDICATE = {"INHIBITOR": "inhibits", "ANTAGONIST": "antagonizes", "AGONIST": "activates",
                    "ACTIVATOR": "activates", "POSITIVE ALLOSTERIC MODULATOR": "activates"}
TARGET_TYPES = {"SINGLE PROTEIN": "protein", "PROTEIN COMPLEX": "protein complex", "PROTEIN FAMILY": "protein family"}


def next_run_id(output_dir: str) -> str:
    prefix = f"run_{datetime.now(timezone.utc):%Y_%m_%d}_"
    existing = [p.name for p in Path(output_dir).glob(f"{prefix}*_target_agent*.json")]
    return f"{prefix}{len(existing) + 1:03d}"


def output_path(cfg: Config, run_id: str, target: str = "", disease: str = "") -> Path:
    query = re.sub(r"[^a-z0-9]+", "_", f"{target}_{disease}".lower()).strip("_")
    suffix = f"_{query[:80].rstrip('_')}" if query else ""
    return Path(cfg.output_dir) / f"{run_id}_target_agent{suffix}.json"


def _empty_report(run_id, objective, status, name, disease, used, versions, warnings, summary, gene=None) -> dict:
    return {
        "agent": AGENT_NAME, "run_id": run_id, "objective": objective, "status": status,
        "target": {"name": name, "gene_symbol": gene, "uniprot_id": None, "pdb_ids": [], "organism": None,
                   "target_type": "protein", "description": ""},
        "disease": {"name": disease, "description": "", "associated_targets": [], "prevalence": None},
        "pathways": [], "mechanisms": [], "known_ligands_or_drugs": [], "relationships": [], "evidence": [],
        "uncertainties": [], "summary": summary,
        "provenance": {"sources_used": used, "retrieved_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                       "versions": versions},
        **({"warnings": warnings} if warnings else {}),
    }


def run_target_agent(objective: Optional[str] = None, *, target: Optional[str] = None, gene: Optional[str] = None,
                     disease: Optional[str] = None, run_id: Optional[str] = None, cfg: Optional[Config] = None,
                     http: Optional[HttpClient] = None, llm=None, write: bool = True,
                     literature_report: Optional[dict] = None) -> dict:
    cfg = cfg or Config.from_env()
    http = http or HttpClient(cfg)
    run_id = run_id or next_run_id(cfg.output_dir)
    warnings: list[str] = []
    used: list[str] = []
    versions: dict[str, str] = {}

    def use(name: str) -> None:
        if name not in used:
            used.append(name)

    if llm is None:
        try:
            llm = GroqClient(cfg, http)
            versions["llm"] = cfg.groq_model
        except LLMError as exc:
            warnings.append(f"LLM unavailable ({exc}); literature claims and synthesis were skipped.")

    # ---- 1. spec -----------------------------------------------------------------
    spec = {"target_name": target, "gene_symbol": gene, "disease": disease}
    if not ((target or gene) and disease) and objective and llm:
        try:
            parsed = llm.complete_json(prompts.SPEC_SYSTEM, json.dumps({"objective": objective}), max_tokens=300)
            for k in spec:
                spec[k] = spec[k] or as_str(parsed.get(k)) or None
        except LLMError as exc:
            warnings.append(f"Could not parse objective: {exc}")
    tname, tgene, dname = spec["target_name"], spec["gene_symbol"], spec["disease"] or ""
    objective = objective or f"Profile {tname or tgene} for {dname}".strip()
    if not (tname or tgene):
        warnings.append("No target name or gene symbol could be determined from the input.")
        return _finish(cfg, write, _empty_report(run_id, objective, "failed", "", dname, used, versions, warnings,
                                                 "The target could not be identified from the request."))
    if not dname:
        warnings.append("No disease was given; disease-specific evidence was skipped.")

    # ---- 2. UniProt: target identity ------------------------------------------
    try:
        entry = uniprot.resolve(http, tname, tgene, cfg.organism_id, cfg.max_pdb)
    except SourceError as exc:
        warnings.append(f"UniProt: {exc}")
        entry = None
    if entry is None:
        warnings.append(f"Target '{tgene or tname}' could not be resolved in UniProtKB (organism {cfg.organism_id}).")
        return _finish(cfg, write, _empty_report(
            run_id, objective, "failed", tname or tgene, dname, used, versions, warnings,
            "The target could not be resolved to a UniProt entry, so no profile was built.", gene=tgene))
    use("UniProt")
    if entry["pdb_ids"]:
        use("PDB (via UniProt cross-references)")
    gene_symbol = entry["gene_symbol"] or tgene
    store = EvidenceStore()
    base_cited: set[str] = set()

    desc = truncate_sentences(entry["function"], 400) if entry["function"] else f"{entry['protein_name']} ({gene_symbol})."
    target_block = {
        "name": entry["protein_name"] or tname or tgene, "gene_symbol": gene_symbol, "uniprot_id": entry["accession"],
        "pdb_ids": entry["pdb_ids"], "organism": entry["organism"], "target_type": "protein", "description": desc,
    }
    uniprot_url = f"https://www.uniprot.org/uniprotkb/{entry['accession']}"
    if entry["function"]:
        base_cited.add(store.add(f"UniProt function annotation for {gene_symbol}", f"UniProt:{entry['accession']}",
                                 uniprot_url, truncate_sentences(entry["function"], 280), DB_CONF))

    # ---- 3. pathways (Reactome via UniProt, KEGG) -------------------------------
    pathways: list[dict] = []
    for r in entry["reactome"][:5]:
        eid = store.add(f"{gene_symbol} is annotated in the Reactome pathway '{r['name'] or r['id']}'",
                        f"Reactome:{r['id']}", f"https://reactome.org/content/detail/{r['id']}",
                        f"UniProt cross-reference to Reactome {r['id']}: {r['name']}", DB_CONF)
        pathways.append({"name": r["name"] or r["id"], "id": r["id"], "db": "Reactome", "eids": [eid]})
    if entry["kegg"]:
        try:
            for k in kegg.pathways(http, entry["kegg"][0], limit=5):
                eid = store.add(f"{gene_symbol} is annotated in the KEGG pathway '{k['name']}'", f"KEGG:{k['id']}",
                                f"https://www.kegg.jp/entry/{k['id']}", f"KEGG pathway {k['id']}: {k['name']}", DB_CONF)
                pathways.append({"name": k["name"], "id": k["id"], "db": "KEGG", "eids": [eid]})
            use("KEGG")
        except SourceError as exc:
            warnings.append(f"KEGG: {exc}")
    if entry["reactome"]:
        use("Reactome (via UniProt)")
    pathways = pathways[: cfg.max_pathways]

    # ---- 4. ChEMBL: mechanisms, known drugs and potent compounds ----------------
    ligands_out: list[dict] = []
    ligand_rels: list[dict] = []
    chembl_ok = False
    try:
        cp = chembl.ligand_profile(http, entry["accession"], cfg.max_ligands)
        chembl_ok = True
        if cp["version"]:
            versions["chembl"] = cp["version"]
        if cp["target_id"]:
            use("ChEMBL")
            target_block["target_type"] = TARGET_TYPES.get(cp["target_type"] or "", (cp["target_type"] or "protein").lower())
            tid = cp["target_id"]
            tid_url = f"https://www.ebi.ac.uk/chembl/target_report_card/{tid}/"
            moa_counts: dict[str, int] = {}
            for m in cp["mechanisms"]:
                if m["moa"]:
                    moa_counts[m["moa"]] = moa_counts.get(m["moa"], 0) + 1
            for moa, n in sorted(moa_counts.items(), key=lambda kv: -kv[1])[:3]:
                store.add(f"ChEMBL records the mechanism of action '{moa}' for {n} drug(s) acting on {gene_symbol}",
                          f"ChEMBL:{tid}", tid_url, moa, DB_CONF)
            if cp["active_total"]:
                store.add(f"ChEMBL holds {cp['active_total']} potent bioactivity records (pChEMBL >= 7) against {gene_symbol}",
                          f"ChEMBL:{tid}", tid_url, f"{cp['active_total']} activities with pChEMBL >= 7", DB_CONF)
            for lg in cp["ligands"]:
                cid = lg["chembl_id"]
                name = lg["name"] or cid
                url = f"https://www.ebi.ac.uk/chembl/compound_report_card/{cid}/"
                if lg["kind"] == "drug":
                    phase = f" (max clinical phase {lg['phase']:g})" if lg["phase"] is not None else ""
                    claim = f"{name} ({cid}) is annotated in ChEMBL as {lg['action'].lower() or 'a modulator'} of {gene_symbol}{phase}"
                    quote, ltype = lg["moa"] or lg["action"], (lg["action"].lower() or "modulator")
                else:
                    claim = f"{name} ({cid}) has measured potency against {gene_symbol} in ChEMBL (pChEMBL {lg['pchembl']})"
                    quote, ltype = f"{lg['std_type']} {lg['std_value']} {lg['std_units']}; pChEMBL {lg['pchembl']}", "bioactive_compound"
                eid = store.add(claim, f"ChEMBL:{cid}", url, quote, DB_CONF)
                pc = None
                if lg.get("inchikey"):
                    try:
                        pc = pubchem.cid_from_inchikey(http, lg["inchikey"])
                        if pc:
                            use("PubChem")
                    except SourceError:
                        pass
                ligands_out.append({"name": name, "type": ltype, "chembl_id": cid, "pubchem_cid": pc,
                                    "smiles": lg.get("smiles"), "evidence_ids": [eid]})
                if lg["kind"] == "drug" and len(ligand_rels) < 5:
                    ligand_rels.append({"subject": name, "predicate": ACTION_PREDICATE.get(lg["action"], "modulates"),
                                        "object": gene_symbol, "evidence_ids": [eid]})
    except SourceError as exc:
        warnings.append(f"ChEMBL: {exc}")
    if chembl_ok and "ChEMBL" not in used:
        warnings.append("No ChEMBL target record was found for this UniProt accession.")

    # ---- 5. Open Targets: disease description and associated targets -------------
    disease_block = {"name": dname, "description": "", "associated_targets": [], "prevalence": None}
    assoc_rel = None
    if dname:
        try:
            ot = opentargets.disease_associations(http, dname, gene_symbol)
        except SourceError as exc:
            warnings.append(f"Open Targets: {exc}")
            ot = None
        if ot:
            use("Open Targets")
            disease_block["associated_targets"] = ot["top_targets"]
            if ot["description"]:
                disease_block["description"] = truncate_sentences(ot["description"], 500)
            url = f"https://platform.opentargets.org/disease/{ot['efo_id']}"
            if ot["description"]:
                base_cited.add(store.add(f"Open Targets disease description for '{ot['name']}' ({ot['efo_id']})",
                                         f"OpenTargets:{ot['efo_id']}", url, truncate_sentences(ot["description"], 280), DB_CONF))
            if ot["gene_score"] is not None:
                score = round(min(0.95, max(0.05, float(ot["gene_score"]))), 2)
                eid = store.add(f"Open Targets ranks {gene_symbol} #{ot['gene_rank']} among targets associated with '{ot['name']}' (score {score})",
                                f"OpenTargets:{ot['efo_id']}", url, f"associationScore={ot['gene_score']:.3f}", score)
                assoc_rel = {"subject": dname, "predicate": "associated_with", "object": gene_symbol, "evidence_ids": [eid]}
            else:
                warnings.append(f"{gene_symbol} is not among the top 50 Open Targets associations for '{ot['name']}' (matched from '{dname}').")
        else:
            warnings.append(f"Open Targets found no disease match for '{dname}'.")
        for d in entry["diseases"]:
            if name_overlap(dname, d["name"]):
                eid = store.add(f"UniProt annotates {gene_symbol} variants in the disease '{d['name']}'",
                                f"UniProt:{entry['accession']}", uniprot_url, truncate_sentences(d["description"] or d["name"], 280), DB_CONF)
                base_cited.add(eid)
                if not disease_block["description"] and d["description"]:
                    disease_block["description"] = truncate_sentences(d["description"], 500)
                break
        if not disease_block["description"]:
            disease_block["description"] = "No disease description was retrieved from the sources."

    # ---- 6. literature -----------------------------------------------------------
    n_papers = n_claims = 0
    if literature_report is not None:
        n_papers, imported_ids = literature.import_verified_claims(
            literature_report, store, cfg.max_papers,
        )
        n_claims = len(imported_ids)
        base_cited.update(imported_ids)
        if imported_ids:
            use("Literature Agent")
        elif n_papers:
            warnings.append("No usable verified claims were provided by the Literature Agent.")
    elif llm is not None:
        names = [n for n in (target_block["name"], gene_symbol, tname) if n]
        papers = literature.gather_papers(http, names, dname, cfg.max_papers, warnings)
        n_papers = len(papers)
        if papers:
            use("Europe PMC (PubMed-indexed)")
            n_claims = literature.extract_claims(llm, store, papers, names, dname, warnings)
        if papers and n_claims == 0:
            warnings.append("No verified literature claims were extracted.")

    # ---- 7. synthesis (LLM text, code-validated ids) -----------------------------
    synth = {"mechanisms": [], "pathway_roles": {}, "relationships": [], "uncertainties": [], "summary": ""}
    if llm is not None:
        try:
            synth = synthesis.synthesize(llm, store, target_block, disease_block,
                                         [{"id": p["id"], "name": p["name"]} for p in pathways])
        except LLMError as exc:
            warnings.append(f"Synthesis failed: {exc}")

    # ---- 8. assemble (all confidences computed in code) ------------------------
    conf = lambda ids: [store.get(i)["confidence"] for i in ids]  # noqa: E731
    cited: set[str] = set(base_cited)

    pathways_out = []
    for p in pathways:
        role, extra = synth["pathway_roles"].get(p["id"], (f"Annotated in {p['db']} as a pathway involving {gene_symbol}.", []))
        ids = list(dict.fromkeys(p["eids"] + extra))
        cited.update(ids)
        pathways_out.append({"name": p["name"], "id": p["id"], "role": role, "evidence_ids": ids})

    mechanisms_out = []
    for m in synth["mechanisms"]:
        cited.update(m["evidence_ids"])
        mechanisms_out.append({"mechanism": m["mechanism"], "confidence": noisy_or(conf(m["evidence_ids"])),
                               "evidence_ids": m["evidence_ids"]})
    for lg in ligands_out:
        cited.update(lg["evidence_ids"])

    rel_inputs = [r for r in [assoc_rel] if r] + ligand_rels
    for p in pathways_out[:3]:
        rel_inputs.append({"subject": gene_symbol, "predicate": "participates_in", "object": p["name"],
                           "evidence_ids": p["evidence_ids"][:1]})
    rel_inputs += synth["relationships"]
    relationships, seen = [], set()
    for r in rel_inputs:
        key = (r["subject"].lower(), r["predicate"], r["object"].lower())
        if key in seen:
            continue
        seen.add(key)
        best = max(r["evidence_ids"], key=lambda i: store.get(i)["confidence"])
        cited.update(r["evidence_ids"])
        relationships.append({"subject": r["subject"], "predicate": r["predicate"], "object": r["object"],
                              "source": store.get(best)["source"], "confidence": noisy_or(conf(r["evidence_ids"]))})

    # uncertainties: rules first, then LLM-stated ones
    types = store.study_types()
    uncertainties = []
    if llm is not None and "clinical" not in types:
        uncertainties.append("No direct human clinical evidence was found in the retrieved sources.")
    if n_claims and not (types & {"clinical", "in_vivo"}):
        uncertainties.append("No clinical or in vivo study type was established for the literature claims.")
    if not entry["pdb_ids"]:
        uncertainties.append("No experimental PDB structure was found for this target.")
    if chembl_ok and not ligands_out:
        uncertainties.append("No known ligands or drugs were found in ChEMBL for this target.")
    if llm is not None and n_papers < 3:
        uncertainties.append(f"Only {n_papers} relevant paper(s) were retrieved, so literature coverage is thin.")
    uncertainties += [u for u in synth["uncertainties"] if u not in uncertainties]

    summary = synth["summary"] or (
        f"{target_block['name']} ({gene_symbol}, UniProt {entry['accession']}) was profiled"
        + (f" for {dname}" if dname else "")
        + f" using {', '.join(used)}. {len(pathways_out)} pathway(s), {len(ligands_out)} known ligand(s) or drug(s) and "
        f"{n_claims} literature claim(s) were collected. Narrative synthesis was unavailable."
    )
    status = "partial" if warnings else "success"
    report = {
        "agent": AGENT_NAME, "run_id": run_id, "objective": objective, "status": status,
        "target": target_block, "disease": disease_block, "pathways": pathways_out, "mechanisms": mechanisms_out,
        "known_ligands_or_drugs": ligands_out, "relationships": relationships,
        "evidence": store.public(cited), "uncertainties": uncertainties, "summary": summary,
        "provenance": {"sources_used": used, "retrieved_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                       "versions": versions},
    }
    if warnings:
        report["warnings"] = warnings
    return _finish(cfg, write, report)


def _finish(cfg: Config, write: bool, report: dict) -> dict:
    problems = validate_report(report)
    if problems:  # a bug in this code, not in the data: fail loudly rather than emit a bad file
        raise RuntimeError(f"Target Agent produced an invalid report: {problems}")
    if write:
        target = report.get("target", {})
        disease = report.get("disease", {})
        path = output_path(
            cfg, report["run_id"],
            target.get("gene_symbol") or target.get("name", ""),
            disease.get("name", ""),
        )
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report
