"""KEGG: pathway names for a gene (best effort, free REST API)."""
from __future__ import annotations

from ..http_client import HttpClient

BASE = "https://rest.kegg.jp"


def _pairs(text: str | None) -> list[list[str]]:
    return [ln.split("\t") for ln in (text or "").splitlines() if "\t" in ln]


def pathways(http: HttpClient, kegg_gene_id: str, limit: int = 5) -> list[dict]:
    """kegg_gene_id looks like 'hsa:1956' (taken from the UniProt cross-reference)."""
    org = kegg_gene_id.split(":")[0]
    links = _pairs(http.get_text(f"{BASE}/link/pathway/{kegg_gene_id}", allow_404=True))
    ids = [p[1].replace("path:", "") for p in links if len(p) >= 2][:limit]
    if not ids:
        return []
    names = {p[0].replace("path:", ""): p[1] for p in _pairs(http.get_text(f"{BASE}/list/pathway/{org}"))}
    out = []
    for pid in ids:
        name = names.get(pid, pid)
        out.append({"id": pid, "name": name.split(" - ")[0].strip()})
    return out
