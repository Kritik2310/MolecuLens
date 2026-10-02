"""Data-source tools for the Literature Agent: ChEMBL (main), PubMed, Europe PMC.
Every function accepts an optional httpx.Client so tests can use a mock transport."""
import re
import time
import xml.etree.ElementTree as ET

import httpx

UA = {"User-Agent": "evods-literature-agent/0.1"}
NCBI = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
EPMC = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
CHEMBL = "https://www.ebi.ac.uk/chembl/api/data"
def _client(client):
    return client or httpx.Client(timeout=30, headers=UA, follow_redirects=True)


def clean(text) -> str:
    text = re.sub(r"</?(p|br|h\d|li|div|ul|ol)[^>]*>", " ", text or "", flags=re.I)  # block tags -> space
    text = re.sub(r"<[^>]+>", "", text)                  # inline tags (i, b, sub, sup) -> removed
    return re.sub(r"\s+", " ", text).strip()


def _paper(source, pmid, doi, title, abstract, year, native_id):
    pid = f"PMID:{pmid}" if pmid else (f"DOI:{doi}" if doi else f"{source.upper()}:{native_id}")
    return {"paper_id": pid, "pmid": str(pmid) if pmid else None, "doi": doi,
            "title": clean(title), "abstract": clean(abstract),
            "year": int(year) if year else None, "source": source}


# ---------------- PubMed ----------------
def _parse_pubmed_xml(xml_text: str) -> list[dict]:
    out = []
    for art in ET.fromstring(xml_text).findall(".//PubmedArticle"):
        pmid = art.findtext(".//PMID")
        t = art.find(".//ArticleTitle")
        title = "".join(t.itertext()) if t is not None else ""
        abstract = " ".join("".join(x.itertext()) for x in art.findall(".//AbstractText"))
        year = art.findtext(".//PubDate/Year") or (art.findtext(".//PubDate/MedlineDate") or "")[:4]
        doi = next((a.text for a in art.findall(".//ArticleId") if a.get("IdType") == "doi"), None)
        out.append(_paper("pubmed", pmid, doi, title, abstract, year if str(year).isdigit() else None, pmid))
    return out


def fetch_pubmed_by_ids(ids, email="", api_key="", client=None) -> list[dict]:
    ids = [str(i) for i in ids if i]
    if not ids:
        return []
    params = {"tool": "evods", "email": email, "db": "pubmed", "id": ",".join(ids), "retmode": "xml"}
    if api_key:
        params["api_key"] = api_key
    r = _client(client).get(f"{NCBI}/efetch.fcgi", params=params)
    r.raise_for_status()
    return _parse_pubmed_xml(r.text)


def search_pubmed(query, limit=10, email="", api_key="", client=None) -> list[dict]:
    c = _client(client)
    params = {"tool": "evods", "email": email, "db": "pubmed", "term": query,
              "retmax": limit, "retmode": "json"}
    if api_key:
        params["api_key"] = api_key
    r = c.get(f"{NCBI}/esearch.fcgi", params=params)
    r.raise_for_status()
    ids = r.json()["esearchresult"]["idlist"]
    if not api_key:
        time.sleep(0.34)                                  # stay under 3 requests/second
    return fetch_pubmed_by_ids(ids, email, api_key, c)


# ---------------- Europe PMC ----------------
def search_europepmc(query, limit=10, client=None) -> list[dict]:
    r = _client(client).get(EPMC, params={"query": query, "format": "json",
                                          "resultType": "core", "pageSize": limit})
    r.raise_for_status()
    out = []
    for x in r.json().get("resultList", {}).get("result", []):
        out.append(_paper("europepmc", x.get("pmid"), x.get("doi"), x.get("title"),
                          x.get("abstractText"), x.get("pubYear"), f"{x.get('source')}:{x.get('id')}"))
    return out


# ---------------- ChEMBL (main source) ----------------
def search_chembl(target_name, limit=10, min_pchembl=6.0, activity_sample=500,
                  email="", api_key="", client=None, organism="Homo sapiens") -> dict:
    """Resolve the target in ChEMBL, find papers (documents) that report potent measured activities
    against it, and return {"summary": {...}, "papers": [...]}.
    Papers whose ChEMBL record has no abstract are completed from PubMed by PMID."""
    c = _client(client)
    r = c.get(f"{CHEMBL}/target/search.json", params={"q": target_name, "limit": 15})
    r.raise_for_status()
    targets = r.json().get("targets", [])
    if not targets:
        return {"summary": {"found": False, "query": target_name}, "papers": []}
    def rank(t):                                          # lower is better; search order breaks ties
        single = t.get("target_type") == "SINGLE PROTEIN"
        org = (t.get("organism") or "").lower() == organism.lower()
        return (0 if (single and org) else 1 if single else 2)
    best = sorted(targets, key=rank)[0]                   # sorted() is stable
    tid = best["target_chembl_id"]

    r = c.get(f"{CHEMBL}/activity.json", params={
        "target_chembl_id": tid, "pchembl_value__gte": min_pchembl,
        "order_by": "-pchembl_value", "limit": activity_sample})
    r.raise_for_status()
    body = r.json()
    acts = body.get("activities", [])
    doc_ids = list(dict.fromkeys(a["document_chembl_id"] for a in acts if a.get("document_chembl_id")))

    release = None
    try:
        s = c.get(f"{CHEMBL}/status.json")
        release = s.json().get("chembl_db_version") if s.status_code == 200 else None
    except Exception:
        pass

    papers = []
    if doc_ids:
        r = c.get(f"{CHEMBL}/document.json", params={
            "document_chembl_id__in": ",".join(doc_ids[: limit * 2]), "limit": limit * 2})
        r.raise_for_status()
        by_id = {d["document_chembl_id"]: d for d in r.json().get("documents", [])}
        for did in doc_ids[: limit * 2]:                  # keep potency order
            d = by_id.get(did)
            if not d or not (d.get("title") or d.get("pubmed_id")):
                continue
            papers.append(_paper("chembl", d.get("pubmed_id"), d.get("doi"), d.get("title"),
                                 d.get("abstract"), d.get("year"), did))
            papers[-1]["chembl_document_id"] = did
            if len(papers) >= limit:
                break
        missing = [p for p in papers if not p["abstract"] and p["pmid"]]
        if missing:
            try:
                filled = {p["pmid"]: p for p in fetch_pubmed_by_ids([m["pmid"] for m in missing], email, api_key, c)}
                for p in missing:
                    if p["pmid"] in filled:
                        p["abstract"] = filled[p["pmid"]]["abstract"]
            except Exception:
                pass                                        # abstract-less papers are dropped later

    summary = {"found": True, "query": target_name, "target_chembl_id": tid,
               "pref_name": best.get("pref_name"), "organism": best.get("organism"),
               "target_type": best.get("target_type"), "min_pchembl": min_pchembl,
               "potent_activity_records_sampled": len(acts),
               "potent_activity_total": (body.get("page_meta") or {}).get("total_count"),
               "documents_with_potent_actives": len(doc_ids), "chembl_release": release}
    return {"summary": summary, "papers": papers}