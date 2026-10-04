"""Europe PMC: free literature search with abstracts (indexes PubMed/MEDLINE)."""
from __future__ import annotations

from ..http_client import HttpClient
from ..util import strip_html

URL = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"


def search(http: HttpClient, query: str, page_size: int = 10) -> list[dict]:
    data = http.get_json(URL, params={
        "query": f"({query}) AND HAS_ABSTRACT:Y AND SRC:MED",
        "format": "json", "resultType": "core", "pageSize": page_size, "sort": "RELEVANCE",
    })
    papers = []
    for r in ((data or {}).get("resultList") or {}).get("result") or []:
        pmid, abstract = r.get("pmid"), strip_html(r.get("abstractText"))
        if not pmid or len(abstract) < 100:
            continue
        papers.append({
            "pmid": str(pmid), "title": strip_html(r.get("title")), "abstract": abstract,
            "year": r.get("pubYear"), "journal": r.get("journalTitle"), "doi": r.get("doi"),
            "pub_types": (r.get("pubTypeList") or {}).get("pubType") or [],
        })
    return papers
