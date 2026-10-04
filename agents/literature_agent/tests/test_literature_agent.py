import httpx
import pytest

from agents.literature_agent import build_literature_graph
from agents.literature_agent.run_live import default_output_path, print_completion
from agents.literature_agent.tools import search_chembl, search_europepmc

SPEC = {"disease": "Y", "target_name": "X", "objective": "inhibitors"}


def paper(pid, pmid, doi, title, abstract, year, source):
    return {"paper_id": pid, "pmid": pmid, "doi": doi, "title": title,
            "abstract": abstract, "year": year, "source": source}


ABS1 = "Protein X drives pathway P in disease Y. Inhibiting X reduces symptoms."
P1_CHEMBL = paper("CHEMBL:D1", "1", "10.1/a", "T1", ABS1, 2024, "chembl")
P1_PUBMED = paper("PMID:1", "1", "10.1/a", "T1", ABS1, 2024, "pubmed")
P1_EPMC = paper("PMID:1", "1", None, "T1", "", 2024, "europepmc")
P2 = paper("PMID:2", "2", None, "T2", "We describe an assay for X.", 2022, "pubmed")
P3_NOABS = paper("PMID:3", "3", None, "T3", "", 2023, "pubmed")
SUMMARY = {"found": True, "target_chembl_id": "CHEMBL1", "potent_activity_total": 120}


def test_default_output_path_identifies_agent_and_query(tmp_path):
    first = default_output_path("EGFR", "non-small cell lung cancer", tmp_path)
    assert first.name.endswith("_literature_agent_egfr_non_small_cell_lung_cancer.json")
    first.touch()
    second = default_output_path("EGFR", "non-small cell lung cancer", tmp_path)
    assert second.name.startswith("run_") and "_002_literature_agent_" in second.name


def test_completion_output_is_concise_and_includes_report_path(capsys, tmp_path):
    report_path = tmp_path / "literature_report.json"
    print_completion({
        "papers": [{}] * 8,
        "claims": [{}] * 55,
        "errors": [],
        "trace": ["verbose trace"],
        "chembl": {"verbose": "summary"},
    }, report_path)

    output = capsys.readouterr().out
    assert output == f"Completed: 8 papers, 55 claims.\nReport saved to: {report_path}\n"
    assert "trace" not in output and "chembl" not in output


def fake_llm(prompt):
    if "VERIFICATION TASK" in prompt:
        return {"verifications": [{"index": 0, "status": "supported", "reason": "Directly stated."}]}
    if "pathway P" in prompt:
        return {"claims": [
            {"type": "mechanism", "text": "X drives P", "entities": ["X", "P"],
             "quote": "Protein X drives pathway P in disease Y."},
            {"type": "mechanism", "text": "made up", "entities": [], "quote": "X cures Y completely."}]}
    return {"claims": []}


def ok_chembl(name, n):
    return {"summary": SUMMARY, "papers": [P1_CHEMBL]}


def run(text_searchers, chembl=ok_chembl, llm=fake_llm, strategy=None):
    g = build_literature_graph(llm, text_searchers, chembl)
    return g.invoke({"spec": SPEC, "strategy": strategy or {"max_papers": 10}})


def test_merges_sources_and_chembl_ranks_first():
    out = run({"pubmed": lambda q, n: [P1_PUBMED, P2, P3_NOABS], "europepmc": lambda q, n: [P1_EPMC]})
    ids = [p["paper_id"] for p in out["papers"]]
    assert ids == ["PMID:1", "PMID:2"]                          # P3 dropped (no abstract)
    assert set(out["papers"][0]["sources"]) == {"chembl", "pubmed", "europepmc"}
    assert out["chembl"]["target_chembl_id"] == "CHEMBL1"


def test_hallucinated_quote_dropped():
    out = run({"pubmed": lambda q, n: [P1_PUBMED]})
    assert len(out["claims"]) == 1 and out["claims"][0]["paper_id"] == "PMID:1"


def test_claim_extraction_accepts_list_response():
    def list_response(prompt):
        if "VERIFICATION TASK" in prompt:
            return {"verifications": [{"index": 0, "status": "supported", "reason": "Directly stated."}]}
        return [{"type": "mechanism", "text": "X drives P", "entities": ["X", "P"],
                 "quote": "Protein X drives pathway P in disease Y."}]

    out = run({"pubmed": lambda q, n: [P1_PUBMED]}, llm=list_response)
    assert len(out["claims"]) == 1
    assert out["claims"][0]["verification_status"] == "supported"


def test_claim_verifier_flags_unsupported_overstatement():
    def verifier_llm(prompt):
        if "VERIFICATION TASK" in prompt:
            return {"verifications": [
                {"index": 0, "status": "supported", "reason": "The abstract directly states this."},
                {"index": 1, "status": "unsupported", "reason": "The abstract says reduces symptoms, not cures."},
            ]}
        return {"claims": [
            {"type": "mechanism", "text": "Protein X drives pathway P in disease Y.", "entities": ["X", "P"],
             "quote": "Protein X drives pathway P in disease Y."},
            {"type": "target_disease_link", "text": "Inhibiting X cures disease Y.", "entities": ["X", "Y"],
             "quote": "Inhibiting X reduces symptoms."},
        ]}

    out = run({"pubmed": lambda q, n: [P1_PUBMED]}, llm=verifier_llm)
    assert [claim["verification_status"] for claim in out["claims"]] == ["supported", "unsupported"]
    assert "not cures" in out["claims"][1]["verification_reason"]


def test_verifier_failure_marks_claim_unverified_and_logs_error():
    def verifier_fails(prompt):
        if "VERIFICATION TASK" in prompt:
            raise TimeoutError("verifier unavailable")
        return {"claims": [{"type": "mechanism", "text": "X drives P", "entities": ["X", "P"],
                           "quote": "Protein X drives pathway P in disease Y."}]}

    out = run({"pubmed": lambda q, n: [P1_PUBMED]}, llm=verifier_fails)
    assert out["claims"][0]["verification_status"] == "unverified"
    assert any(error["node"] == "verify_claims" for error in out["errors"])


def test_chembl_failure_is_logged_not_fatal():
    def bad(name, n): raise TimeoutError("chembl down")
    out = run({"pubmed": lambda q, n: [P2]}, chembl=bad)
    assert out["papers"] and out["chembl"]["found"] is False
    assert any(e["node"] == "search_chembl" for e in out["errors"])


def test_text_source_failure_is_logged_not_fatal():
    def bad(q, n): raise TimeoutError("down")
    out = run({"pubmed": lambda q, n: [P2], "europepmc": bad})
    assert out["papers"] and any(e.get("source") == "europepmc" for e in out["errors"])


def test_all_text_sources_failing_raises_when_chembl_empty():
    def bad(q, n): raise TimeoutError("down")
    with pytest.raises(Exception):
        run({"pubmed": bad}, chembl=lambda name, n: {"summary": {"found": False}, "papers": []},
            strategy={"max_papers": 10, "sources": ["pubmed"]})


def test_sources_switch_respected():
    called = []
    out = run({"pubmed": lambda q, n: called.append("pubmed") or [P2],
               "europepmc": lambda q, n: called.append("europepmc") or []},
              strategy={"max_papers": 10, "sources": ["pubmed"]})
    assert set(called) == {"pubmed"} and out["chembl"] == {"skipped": True}


def test_max_papers_respected_newest_first_among_non_chembl():
    many = [paper(f"PMID:{i}", str(i), f"10/{i}", f"T{i}", ABS1, 2000 + i, "pubmed") for i in range(30)]
    out = run({"pubmed": lambda q, n: many}, chembl=lambda name, n: {"summary": {}, "papers": []},
              strategy={"max_papers": 5, "sources": ["chembl", "pubmed"]})
    assert len(out["papers"]) == 5 and out["papers"][0]["year"] == 2029


# ---- tool parsing tests with a mock HTTP server (shapes follow the public API docs; verify live) ----
def test_chembl_tool_flow():
    def handler(req: httpx.Request):
        p = req.url.path
        if p.endswith("/target/search.json"):
            return httpx.Response(200, json={"targets": [
                {"target_chembl_id": "CHEMBL9", "pref_name": "Other", "target_type": "PROTEIN FAMILY"},
                {"target_chembl_id": "CHEMBL1", "pref_name": "Protein X", "organism": "Homo sapiens",
                 "target_type": "SINGLE PROTEIN"}]})
        if p.endswith("/activity.json"):
            assert req.url.params["target_chembl_id"] == "CHEMBL1"
            return httpx.Response(200, json={"page_meta": {"total_count": 77}, "activities": [
                {"document_chembl_id": "CHEMBL_D1"}, {"document_chembl_id": "CHEMBL_D1"},
                {"document_chembl_id": "CHEMBL_D2"}]})
        if p.endswith("/document.json"):
            return httpx.Response(200, json={"documents": [
                {"document_chembl_id": "CHEMBL_D1", "pubmed_id": 111, "doi": "10.1/x", "title": "Doc one",
                 "abstract": "Compound A inhibits X.", "year": 2021},
                {"document_chembl_id": "CHEMBL_D2", "pubmed_id": 222, "title": "Doc two", "abstract": None, "year": 2020}]})
        if p.endswith("/status.json"):
            return httpx.Response(200, json={"chembl_db_version": "ChEMBL_TEST"})
        if p.endswith("/efetch.fcgi"):
            return httpx.Response(200, text="""<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>222</PMID>
              <Article><ArticleTitle>Doc two</ArticleTitle><Abstract><AbstractText>Filled from PubMed.</AbstractText></Abstract>
              </Article></MedlineCitation></PubmedArticle></PubmedArticleSet>""")
        return httpx.Response(404)
    c = httpx.Client(transport=httpx.MockTransport(handler))
    res = search_chembl("X", limit=5, client=c)
    s = res["summary"]
    assert s["target_chembl_id"] == "CHEMBL1" and s["documents_with_potent_actives"] == 2
    assert s["potent_activity_total"] == 77 and s["chembl_release"] == "ChEMBL_TEST"
    assert [p["pmid"] for p in res["papers"]] == ["111", "222"]
    assert res["papers"][1]["abstract"] == "Filled from PubMed."      # abstract hydrated by PMID


def test_chembl_target_not_found():
    c = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"targets": []})))
    assert search_chembl("nothing", client=c)["summary"]["found"] is False


def test_europepmc_parsing():
    body = {"resultList": {"result": [{"id": "123", "source": "MED", "pmid": "123", "doi": "10.1/z",
            "title": "A <i>title</i>", "abstractText": "An <b>abstract</b>.", "pubYear": "2023"}]}}
    c = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=body)))
    p = search_europepmc("x", 5, client=c)[0]
    assert p["paper_id"] == "PMID:123" and p["title"] == "A title" and p["abstract"] == "An abstract."


def test_chembl_prefers_human_over_mouse():
    def handler(req):
        p = req.url.path
        if p.endswith("/target/search.json"):
            return httpx.Response(200, json={"targets": [
                {"target_chembl_id": "MOUSE1", "pref_name": "EGFR", "organism": "Mus musculus", "target_type": "SINGLE PROTEIN"},
                {"target_chembl_id": "HUMAN1", "pref_name": "EGFR", "organism": "Homo sapiens", "target_type": "SINGLE PROTEIN"}]})
        if p.endswith("/activity.json"):
            assert req.url.params["target_chembl_id"] == "HUMAN1"
            return httpx.Response(200, json={"page_meta": {"total_count": 0}, "activities": []})
        return httpx.Response(404)
    c = httpx.Client(transport=httpx.MockTransport(handler))
    assert search_chembl("EGFR", client=c)["summary"]["target_chembl_id"] == "HUMAN1"


def test_llm_failing_for_every_paper_raises_clear_error():
    def bad_llm(prompt): raise ValueError("model_not_found")
    with pytest.raises(RuntimeError, match="LLM failed for every paper"):
        run({"pubmed": lambda q, n: [P1_PUBMED]}, llm=bad_llm)