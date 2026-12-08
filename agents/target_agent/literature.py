"""Literature step: Europe PMC search -> LLM claim extraction -> verbatim quote verification."""
from __future__ import annotations

import json
from typing import Optional
from urllib.parse import quote as url_quote

from . import prompts
from .evidence import DIRECT_FACTOR, LIT_STUDY_TYPES, EvidenceStore, literature_confidence, verify_quote
from .http_client import HttpClient, SourceError
from .llm import LLMError
from .sources import europepmc
from .util import as_list, as_str, norm_ws

BATCH = 4
MAX_CLAIMS_PER_PAPER = 3


def build_queries(names: list[str], disease: str) -> list[str]:
    t = " OR ".join(f'"{n}"' for n in dict.fromkeys(n for n in names if n))
    queries = []
    if disease:
        queries.append(f'({t}) AND ("{disease}")')
    queries.append(f"({t}) AND (inhibitor OR inhibition OR mechanism OR pathway)")
    return queries


def gather_papers(http: HttpClient, names: list[str], disease: str, max_papers: int, warnings: list[str]) -> list[dict]:
    per_query = []
    source_warnings = set()
    for q in build_queries(names, disease):
        try:
            per_query.append(europepmc.search(http, q, page_size=max_papers))
        except SourceError as exc:
            warning = f"Europe PMC: {exc}"
            if warning not in source_warnings:
                warnings.append(warning)
                source_warnings.add(warning)
    papers, seen = [], set()
    for rank in range(max_papers):  # interleave queries so both are represented
        for results in per_query:
            if rank < len(results) and results[rank]["pmid"] not in seen:
                seen.add(results[rank]["pmid"])
                papers.append(results[rank])
    return papers[:max_papers]


def _normalise(value: str, allowed: set[str], default: str) -> str:
    v = as_str(value).lower().replace(" ", "_").replace("-", "_")
    return v if v in allowed else default


def extract_claims(llm, store: EvidenceStore, papers: list[dict], names: list[str], disease: str,
                   warnings: list[str]) -> int:
    """Add verified literature claims to the store. Returns the number added."""
    added = 0
    by_pmid = {p["pmid"]: p for p in papers}
    for i in range(0, len(papers), BATCH):
        batch = papers[i: i + BATCH]
        payload = {
            "target_names": names, "disease": disease,
            "papers": [{"pmid": p["pmid"], "title": p["title"], "abstract": p["abstract"][:2500]} for p in batch],
        }
        try:
            out = llm.complete_json(prompts.EXTRACT_SYSTEM, json.dumps(payload), max_tokens=2500)
        except LLMError as exc:
            warnings.append(f"Claim extraction failed for a batch of papers: {exc}")
            continue
        per_paper: dict[str, int] = {}
        for c in as_list(out.get("claims")):
            if not isinstance(c, dict):
                continue
            pmid = as_str(c.get("pmid"))
            paper = by_pmid.get(pmid)
            claim = as_str(c.get("claim"))
            if not paper or not claim or per_paper.get(pmid, 0) >= MAX_CLAIMS_PER_PAPER:
                continue
            quote = verify_quote(as_str(c.get("quote")), paper["abstract"])
            if quote is None:  # unverifiable claims are dropped, never kept
                continue
            study = _normalise(c.get("study_type"), LIT_STUDY_TYPES, "unclear")
            if "Review" in paper["pub_types"]:
                study = "review"
            direct = _normalise(c.get("directness"), set(DIRECT_FACTOR), "indirect")
            store.add(
                claim=claim, source=f"PubMed:{pmid}", url=f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
                quote=quote, confidence=literature_confidence(study, direct), study_type=study,
            )
            per_paper[pmid] = per_paper.get(pmid, 0) + 1
            added += 1
    return added


def import_verified_claims(report: dict, store: EvidenceStore, max_papers: int) -> tuple[int, set[str]]:
    """Reuse supported upstream claims with matching paper IDs and verbatim quotes."""
    papers = {
        p["paper_id"]: p for p in as_list(report.get("papers"))[:max_papers]
        if isinstance(p, dict) and isinstance(p.get("paper_id"), str)
    }
    evidence_ids = set()
    per_paper: dict[str, int] = {}
    for claim in as_list(report.get("claims")):
        if not isinstance(claim, dict) or claim.get("verification_status") != "supported":
            continue
        paper_id = as_str(claim.get("paper_id"))
        paper = papers.get(paper_id)
        if not paper or per_paper.get(paper_id, 0) >= MAX_CLAIMS_PER_PAPER:
            continue
        text = as_str(claim.get("text"))
        quote = norm_ws(as_str(claim.get("quote")))
        abstract = norm_ws(as_str(paper.get("abstract")))
        if not text or len(quote) < 15 or quote.casefold() not in abstract.casefold():
            continue
        pmid, doi = as_str(paper.get("pmid")), as_str(paper.get("doi"))
        if pmid.isascii() and pmid.isdigit():
            source, url = f"PubMed:{pmid}", f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/"
        elif doi.startswith("10.") and "/" in doi:
            source, url = f"DOI:{doi}", "https://doi.org/" + url_quote(doi, safe="/")
        else:
            continue
        evidence_ids.add(store.add(
            claim=text, source=source, url=url, quote=quote[:300],
            confidence=literature_confidence("unclear", "indirect"), study_type="unclear",
        ))
        per_paper[paper_id] = per_paper.get(paper_id, 0) + 1
    return len(papers), evidence_ids
