"""Standalone Literature Agent (LangGraph).
Sources: ChEMBL (main), PubMed, Europe PMC. LLM and tools are injected for easy testing."""
import json
import operator
import re
from typing import Annotated, Callable, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import RetryPolicy

ALL_SOURCES = ["chembl", "pubmed", "europepmc"]


class LitState(TypedDict, total=False):
    spec: dict                  # {"disease": "...", "target_name": "...", "objective": "..."}
    strategy: dict              # {"max_papers": 20, "sources": [...]}
    plan: dict                  # optional: {"literature_queries": [...]}
    queries: list
    chembl: dict                # structured ChEMBL summary (target id, potent activity counts, release)
    raw_papers: list
    papers: list
    claims: list
    errors: Annotated[list, operator.add]
    trace: Annotated[list, operator.add]


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip().lower()


def default_queries(spec: dict) -> list[str]:
    t, d, o = spec.get("target_name", ""), spec.get("disease", ""), spec.get("objective", "")
    qs = [f"{t} {d}", f"{t} inhibitor {d}", f"{t} mechanism"]
    if o:
        qs.append(f"{t} {o}")
    return [q.strip() for q in qs if q.strip()]


EXTRACT_PROMPT = """Extract factual claims from the text. Use ONLY the given text.
Return JSON: {{"claims":[{{"type":"mechanism|target_disease_link|molecule_activity|method|limitation",
"text":"...","entities":["..."],"quote":"exact sentence copied from the text"}}]}}
If the text supports no claim, return {{"claims":[]}}.
TITLE: {title}
TEXT: {abstract}"""

VERIFY_PROMPT = """VERIFICATION TASK
Act as a skeptical evidence verifier. Assess each proposed claim using ONLY the paper abstract.
Mark a claim supported only when the abstract directly supports every material part of it.
A quote appearing in the abstract is not sufficient if the claim adds or strengthens information.
Use unsupported when the claim conflicts with or adds unsupported details to the abstract.
Use uncertain when the evidence is ambiguous or insufficient.
Return JSON with one result per input claim, preserving its index:
{{"verifications":[{{"index":0,"status":"supported|unsupported|uncertain","reason":"brief explanation"}}]}}
ABSTRACT: {abstract}
CLAIMS: {claims}"""


def _keys(p: dict) -> list[str]:
    ks = []
    if p.get("pmid"):
        ks.append("pmid:" + str(p["pmid"]))
    if p.get("doi"):
        ks.append("doi:" + p["doi"].lower())
    if p.get("title"):
        ks.append("title:" + norm(p["title"]))
    return ks


def merge_papers(raw: list[dict]) -> tuple[list[dict], int]:
    """Deduplicate across sources. Merge source lists and fill missing fields. Returns (papers, n_no_abstract)."""
    papers, index, no_abs = [], {}, 0
    for p in raw:
        hit = next((index[k] for k in _keys(p) if k in index), None)
        if hit is None:
            q = dict(p)
            q["sources"] = [p["source"]]
            papers.append(q)
            hit = len(papers) - 1
        else:
            q = papers[hit]
            if p["source"] not in q["sources"]:
                q["sources"].append(p["source"])
            for f in ("pmid", "doi", "year", "title", "chembl_document_id"):
                if not q.get(f) and p.get(f):
                    q[f] = p[f]
            if len(p.get("abstract", "")) > len(q.get("abstract", "")):
                q["abstract"] = p["abstract"]
        if papers[hit].get("pmid"):
            papers[hit]["paper_id"] = f"PMID:{papers[hit]['pmid']}"
        for k in _keys(papers[hit]):
            index[k] = hit
    kept = [p for p in papers if p.get("abstract")]
    no_abs = len(papers) - len(kept)
    return kept, no_abs


def build_literature_graph(llm_json: Callable[[str], dict | list],
                           text_searchers: dict[str, Callable[[str, int], list[dict]]],
                           chembl_search: Callable[[str, int], dict] | None = None,
                           checkpointer=None):
    """llm_json(prompt) -> JSON object or list.
    text_searchers = {"pubmed": fn(query, limit), "europepmc": fn}.
    chembl_search(target_name, limit) -> {"summary": {...}, "papers": [...]}."""

    def sources_of(state):
        return state.get("strategy", {}).get("sources", ALL_SOURCES)

    def build_queries(state: LitState):
        qs = state.get("plan", {}).get("literature_queries") or default_queries(state["spec"])
        return {"queries": qs[:5], "trace": [{"node": "build_queries", "n": len(qs[:5])}]}

    def search_chembl_node(state: LitState):
        if "chembl" not in sources_of(state) or chembl_search is None:
            return {"chembl": {"skipped": True}, "raw_papers": []}
        limit = state.get("strategy", {}).get("max_papers", 20)
        try:
            res = chembl_search(state["spec"]["target_name"], limit)
        except Exception as e:                            # ChEMBL down must not kill the run
            return {"chembl": {"found": False, "error": str(e)}, "raw_papers": [],
                    "errors": [{"node": "search_chembl", "message": str(e)}]}
        return {"chembl": res["summary"], "raw_papers": res["papers"],
                "trace": [{"node": "search_chembl", "found": res["summary"].get("found"),
                           "papers": len(res["papers"])}]}

    def search_text_sources(state: LitState):
        st = state.get("strategy", {})
        per_q = max(3, st.get("max_papers", 20) // max(1, len(state["queries"])))
        raw, errors, tried = list(state.get("raw_papers", [])), [], 0
        for name in [s for s in sources_of(state) if s != "chembl"]:
            fn = text_searchers.get(name)
            if not fn:
                continue
            for q in state["queries"]:
                tried += 1
                try:
                    raw += fn(q, per_q)
                except Exception as e:                    # one failing source must not kill the node
                    errors.append({"node": "search_text_sources", "source": name, "query": q, "message": str(e)})
        if not raw and tried and len(errors) == tried:
            raise RuntimeError("all sources failed")      # RetryPolicy retries the node
        return {"raw_papers": raw, "errors": errors,
                "trace": [{"node": "search_text_sources", "raw_total": len(raw)}]}

    def dedupe_rank(state: LitState):
        papers, no_abs = merge_papers(state["raw_papers"])
        # ChEMBL papers first (main source), then papers found by more sources, then newest
        papers.sort(key=lambda p: (0 if "chembl" in p["sources"] else 1, -len(p["sources"]), -(p.get("year") or 0)))
        papers = papers[: state.get("strategy", {}).get("max_papers", 20)]
        return {"papers": papers, "trace": [{"node": "dedupe_rank", "n": len(papers), "dropped_no_abstract": no_abs}]}

    def extract_claims(state: LitState):
        claims, errors, dropped = [], [], 0
        for p in state["papers"]:
            try:
                out = llm_json(EXTRACT_PROMPT.format(title=p["title"], abstract=p["abstract"]))
            except Exception as e:
                errors.append({"node": "extract_claims", "paper": p["paper_id"], "message": str(e)})
                continue
            if isinstance(out, list):
                extracted_claims = out
            elif isinstance(out, dict):
                extracted_claims = out.get("claims", [])
            else:
                errors.append({"node": "extract_claims", "paper": p["paper_id"],
                               "message": "LLM response must be a JSON object or claims list"})
                continue
            if not isinstance(extracted_claims, list) or any(not isinstance(c, dict) for c in extracted_claims):
                errors.append({"node": "extract_claims", "paper": p["paper_id"],
                               "message": "LLM response claims must be a list of objects"})
                continue
            paper_claims = []
            for c in extracted_claims:
                quote = norm(c.get("quote", ""))
                if not quote or quote not in norm(p["abstract"]):   # hallucination guard
                    dropped += 1
                    continue
                paper_claims.append({"paper_id": p["paper_id"], "sources": p["sources"], "type": c.get("type"),
                                     "text": c.get("text"), "entities": c.get("entities", []), "quote": c["quote"]})
            if not paper_claims:
                continue
            verification = {}
            try:
                result = llm_json(VERIFY_PROMPT.format(
                    abstract=p["abstract"],
                    claims=json.dumps([{"index": index, "text": claim["text"], "quote": claim["quote"]}
                                       for index, claim in enumerate(paper_claims)], ensure_ascii=False),
                ))
                if not isinstance(result, dict):
                    raise ValueError("Verifier response must be a JSON object")
                verdicts = result.get("verifications")
                if not isinstance(verdicts, list):
                    raise ValueError("Verifier response is missing a verifications list")
                for verdict in verdicts:
                    if not isinstance(verdict, dict):
                        continue
                    index = verdict.get("index")
                    status = verdict.get("status")
                    if type(index) is int and 0 <= index < len(paper_claims) and isinstance(status, str) and status in {
                            "supported", "unsupported", "uncertain"}:
                        verification[index] = (status, str(verdict.get("reason") or "No reason provided."))
            except Exception as e:
                errors.append({"node": "verify_claims", "paper": p["paper_id"], "message": str(e)})
            for index, claim in enumerate(paper_claims):
                status, reason = verification.get(
                    index, ("unverified", "Verifier did not return a valid verdict for this claim."))
                claim.update({"claim_id": f"c-{len(claims) + 1:03d}",
                              "verification_status": status, "verification_reason": reason})
                claims.append(claim)
        if state["papers"] and len(errors) == len(state["papers"]):
            if all(error["node"] == "extract_claims" for error in errors):
                raise RuntimeError(f"LLM failed for every paper. First error: {errors[0]['message']}")
        return {"claims": claims, "errors": errors,
                "trace": [{"node": "extract_claims", "claims": len(claims), "dropped": dropped,
                           "supported": sum(c["verification_status"] == "supported" for c in claims),
                           "unsupported": sum(c["verification_status"] == "unsupported" for c in claims),
                           "uncertain": sum(c["verification_status"] == "uncertain" for c in claims),
                           "unverified": sum(c["verification_status"] == "unverified" for c in claims)}]}

    g = StateGraph(LitState)
    g.add_node("build_queries", build_queries)
    g.add_node("search_chembl", search_chembl_node)
    g.add_node("search_text_sources", search_text_sources, retry_policy=RetryPolicy(max_attempts=3))
    g.add_node("dedupe_rank", dedupe_rank)
    g.add_node("extract_claims", extract_claims)
    g.add_edge(START, "build_queries")
    g.add_edge("build_queries", "search_chembl")
    g.add_edge("search_chembl", "search_text_sources")
    g.add_edge("search_text_sources", "dedupe_rank")
    g.add_edge("dedupe_rank", "extract_claims")
    g.add_edge("extract_claims", END)
    return g.compile(checkpointer=checkpointer)