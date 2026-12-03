"""Open Targets Platform: disease description and top associated targets (free GraphQL API)."""
from __future__ import annotations

from typing import Optional

from ..http_client import HttpClient
from ..util import norm_ws

URL = "https://api.platform.opentargets.org/api/v4/graphql"
SEARCH_Q = """query($q:String!){search(queryString:$q, entityNames:["disease"], page:{index:0,size:3}){hits{id name description}}}"""
DISEASE_Q = """query($id:String!){disease(efoId:$id){id name description associatedTargets(page:{index:0,size:50}){count rows{score target{approvedSymbol}}}}}"""


def disease_associations(http: HttpClient, disease_name: str, gene: Optional[str]) -> Optional[dict]:
    hits = ((((http.post_json(URL, {"query": SEARCH_Q, "variables": {"q": disease_name}}) or {}).get("data") or {})
             .get("search") or {}).get("hits")) or []
    if not hits:
        return None
    efo = hits[0]["id"]
    d = (((http.post_json(URL, {"query": DISEASE_Q, "variables": {"id": efo}}) or {}).get("data") or {}).get("disease"))
    if not d:
        return None
    rows = ((d.get("associatedTargets") or {}).get("rows")) or []
    symbols = [(r.get("target") or {}).get("approvedSymbol") for r in rows]
    gene_score = gene_rank = None
    if gene:
        for i, r in enumerate(rows, 1):
            if ((r.get("target") or {}).get("approvedSymbol") or "").upper() == gene.upper():
                gene_score, gene_rank = r.get("score"), i
                break
    return {
        "efo_id": efo, "name": d.get("name") or hits[0].get("name"),
        "description": norm_ws(d.get("description") or ""),
        "top_targets": [s for s in symbols if s][:10],
        "gene_score": gene_score, "gene_rank": gene_rank,
    }
