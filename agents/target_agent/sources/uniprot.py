"""UniProtKB: target identity, function, diseases, PDB and pathway cross-references."""
from __future__ import annotations

import re
from typing import Any, Optional

from ..http_client import HttpClient
from ..util import norm_ws

URL = "https://rest.uniprot.org/uniprotkb/search"
FIELDS = "accession,id,gene_names,protein_name,organism_name,cc_function,cc_disease,xref_pdb,xref_reactome,xref_kegg"


def _protein_name(r: dict) -> str:
    pd = r.get("proteinDescription") or {}
    for key in ("recommendedName", "submissionNames", "alternativeNames"):
        val = pd.get(key)
        if isinstance(val, list):
            val = val[0] if val else None
        if val:
            name = (val.get("fullName") or {}).get("value")
            if name:
                return name
    return ""


def _resolution(props: list) -> float:
    for p in props or []:
        if p.get("key") == "Resolution":
            m = re.search(r"[\d.]+", p.get("value", ""))
            if m:
                try:
                    return float(m.group())
                except ValueError:
                    pass
    return 99.0


def parse_entry(r: dict) -> dict:
    genes = r.get("genes") or []
    gene = ((genes[0].get("geneName") or {}).get("value") if genes else None) or None
    function, diseases = "", []
    for c in r.get("comments") or []:
        if c.get("commentType") == "FUNCTION" and not function:
            function = norm_ws(" ".join(t.get("value", "") for t in c.get("texts") or []))
        elif c.get("commentType") == "DISEASE" and c.get("disease"):
            d = c["disease"]
            diseases.append({
                "name": d.get("diseaseId", ""), "acronym": d.get("acronym", ""),
                "description": norm_ws(d.get("description", "")),
                "mim": (d.get("diseaseCrossReference") or {}).get("id"),
            })
    pdb, reactome, kegg = [], [], []
    for x in r.get("uniProtKBCrossReferences") or []:
        db, props = x.get("database"), x.get("properties") or []
        if db == "PDB":
            pdb.append((_resolution(props), x.get("id")))
        elif db == "Reactome":
            name = next((p.get("value") for p in props if p.get("key") == "PathwayName"), "")
            reactome.append({"id": x.get("id"), "name": name})
        elif db == "KEGG":
            kegg.append(x.get("id"))
    pdb.sort(key=lambda t: (t[0], t[1] or ""))
    return {
        "accession": r.get("primaryAccession"),
        "entry_id": r.get("uniProtkbId"),
        "gene_symbol": gene,
        "protein_name": _protein_name(r),
        "organism": (r.get("organism") or {}).get("scientificName"),
        "function": function,
        "diseases": diseases,
        "pdb_ids": [i for _, i in pdb if i],
        "reactome": [x for x in reactome if x["id"]],
        "kegg": [k for k in kegg if k],
    }


def _query(name: Optional[str], gene: Optional[str], organism_id: int, use_gene: bool) -> str:
    base = f"(organism_id:{organism_id}) AND (reviewed:true)"
    if use_gene and gene:
        return f"(gene_exact:{gene}) AND {base}"
    term = (name or gene or "").replace('"', "")
    return f"({term}) AND {base}"


def pick_best(entries: list[dict], name: Optional[str], gene: Optional[str]) -> Optional[dict]:
    def score(e: dict) -> int:
        s = 0
        sym, pn = (e.get("gene_symbol") or "").upper(), (e.get("protein_name") or "").lower()
        if gene and sym == gene.upper():
            s += 3
        if name and name.upper() == sym:
            s += 2
        if name and name.lower() == pn:
            s += 2
        elif name and name.lower() in pn:
            s += 1
        return s

    if not entries:
        return None
    return max(entries, key=score)  # max() keeps the first (most relevant) on ties


def resolve(http: HttpClient, name: Optional[str], gene: Optional[str], organism_id: int, max_pdb: int = 10) -> Optional[dict]:
    attempts = [True, False] if gene else [False]
    for use_gene in attempts:
        data: Any = http.get_json(
            URL, params={"query": _query(name, gene, organism_id, use_gene), "fields": FIELDS, "format": "json", "size": 5}
        )
        entries = [parse_entry(r) for r in (data or {}).get("results", [])]
        best = pick_best(entries, name, gene)
        if best:
            best["pdb_ids"] = best["pdb_ids"][:max_pdb]
            return best
    return None
