import json
import os
import tempfile
import unittest

from agents.target_agent import Config, run_target_agent, validate_report
from agents.target_agent.__main__ import print_completion
from agents.target_agent.evidence import noisy_or, verify_quote, literature_confidence
from agents.target_agent.http_client import HttpClient
from agents.target_agent.tests.fakes import ABSTRACT, FakeLLM, FakeSession


def make(overrides=None, llm="fake"):
    tmp = tempfile.mkdtemp()
    cfg = Config(cache_dir=os.path.join(tmp, "c"), output_dir=os.path.join(tmp, "o"), retry_backoff=0, retries=1)
    http = HttpClient(cfg, session=FakeSession(overrides))
    return cfg, http, (FakeLLM() if llm == "fake" else None)


class Helpers(unittest.TestCase):
    def test_completion_output_is_concise_and_shows_report_path(self):
        from io import StringIO
        from contextlib import redirect_stdout

        output = StringIO()
        with redirect_stdout(output):
            print_completion(
                {"status": "partial", "warnings": ["source warning details"]},
                "outputs/report.json",
            )

        self.assertEqual(
            output.getvalue(),
            "Completed with status 'partial' (1 warning(s)).\n"
            "Report generated: outputs/report.json\n",
        )
        self.assertNotIn("source warning details", output.getvalue())

    def test_default_groq_model_is_current(self):
        self.assertEqual(Config().groq_model, "openai/gpt-oss-120b")

    def test_verify_quote_exact_and_case(self):
        q = verify_quote("inhibition of protein kinase z reduced proliferation markers in a cell line model.", ABSTRACT)
        self.assertTrue(q and q in ABSTRACT.replace("  ", " ").lower() or q in ABSTRACT)

    def test_verify_quote_rejects_fabrication(self):
        self.assertIsNone(verify_quote("PKZ inhibitors cured every patient in a clinical trial of the disease.", ABSTRACT))

    def test_verify_quote_snaps_to_sentence(self):
        q = verify_quote("Inhibition of Protein Kinase Z reduced proliferation markers in cell line model.", ABSTRACT)
        self.assertIn(q, ABSTRACT)

    def test_noisy_or(self):
        self.assertEqual(noisy_or([]), 0.0)
        self.assertEqual(noisy_or([0.5, 0.5]), 0.75)
        self.assertEqual(noisy_or([0.9, 0.9, 0.9]), 0.95)  # capped

    def test_literature_confidence(self):
        self.assertEqual(literature_confidence("in_vitro", "direct"), 0.65)
        self.assertEqual(literature_confidence("clinical", "indirect"), 0.68)


class Pipeline(unittest.TestCase):
    def run_full(self, **kw):
        cfg, http, llm = make(**kw)
        r = run_target_agent("Find inhibitors for PKZ in fictional lung disease", target="PKZ", disease="fictional lung disease",
                             run_id="run_test_001", cfg=cfg, http=http, llm=llm)
        return cfg, r

    def test_full_run_matches_schema_and_is_grounded(self):
        cfg, r = self.run_full()
        self.assertEqual(validate_report(r), [])
        self.assertEqual(r["status"], "success", r.get("warnings"))
        self.assertEqual(list(r)[:4], ["agent", "run_id", "objective", "status"])
        t = r["target"]
        self.assertEqual((t["uniprot_id"], t["gene_symbol"], t["organism"], t["target_type"]),
                         ("P99999", "PKZ", "Homo sapiens", "protein"))
        self.assertEqual(t["pdb_ids"], ["9BBB", "9AAA"])  # best resolution first
        self.assertIn("phosphorylates", t["description"])
        self.assertEqual(r["disease"]["associated_targets"], ["OTHER1", "PKZ"])
        names = {p["id"] for p in r["pathways"]}
        self.assertEqual(names, {"R-HSA-000001", "hsa04999"})
        drugs = {l["name"]: l for l in r["known_ligands_or_drugs"]}
        self.assertEqual(drugs["TESTINIB"]["chembl_id"], "CHEMBL111")
        self.assertEqual(drugs["TESTINIB"]["pubchem_cid"], "4242")
        self.assertEqual(drugs["TESTINIB"]["smiles"], "CCO")
        self.assertIsNone(drugs["CHEMBL222"]["smiles"])
        self.assertEqual(drugs["TESTINIB"]["type"], "inhibitor")
        self.assertIn("CHEMBL222", drugs["CHEMBL222"]["name"])  # unnamed compound falls back to its ID
        self.assertEqual(r["provenance"]["versions"]["chembl"], "ChEMBL_TEST")
        self.assertTrue(os.path.exists(os.path.join(
            cfg.output_dir, "run_test_001_target_agent_pkz_fictional_lung_disease.json")))

    def test_hallucination_guards(self):
        _, r = self.run_full()
        lit = [e for e in r["evidence"] if e["source"].startswith("PubMed")]
        self.assertEqual(len(lit), 1)  # fabricated quote dropped
        self.assertIn(lit[0]["quote"], ABSTRACT)
        self.assertEqual(lit[0]["confidence"], 0.65)
        ids = {e["id"] for e in r["evidence"]}
        self.assertNotIn("ev_999", json.dumps(r))
        self.assertEqual(len(r["mechanisms"]), 1)  # mechanism with only a fake id dropped
        self.assertGreater(r["mechanisms"][0]["confidence"], 0.65)  # 2 supports combine
        preds = {x["predicate"] for x in r["relationships"]}
        self.assertNotIn("cures", preds)
        self.assertIn("overexpressed_in", preds)
        self.assertIn("associated_with", preds)
        self.assertIn("inhibits", preds)
        for sec in ("pathways", "mechanisms", "known_ligands_or_drugs"):
            for item in r[sec]:
                self.assertTrue(set(item["evidence_ids"]) <= ids)

    def test_uncertainties_are_rule_based(self):
        _, r = self.run_full()
        joined = " ".join(r["uncertainties"])
        self.assertIn("clinical", joined)
        self.assertIn("in vitro", joined)
        self.assertIn("Only one paper", joined)

    def test_unresolvable_target_fails_cleanly(self):
        cfg, http, llm = make({"rest.uniprot.org": (200, {"results": []})})
        r = run_target_agent(target="NOPE", disease="x", run_id="run_test_002", cfg=cfg, http=http, llm=llm)
        self.assertEqual(r["status"], "failed")
        self.assertEqual(validate_report(r), [])
        self.assertTrue(r["warnings"])

    def test_source_outage_gives_partial(self):
        cfg, http, llm = make({"/mechanism.json": (500, "boom")})
        r = run_target_agent(target="PKZ", disease="fictional lung disease", run_id="run_test_003", cfg=cfg, http=http, llm=llm)
        self.assertEqual(r["status"], "partial")
        self.assertEqual(validate_report(r), [])
        self.assertTrue(any("ChEMBL" in w for w in r["warnings"]))
        self.assertTrue(r["pathways"])  # everything else still delivered

    def test_europe_pmc_outage_is_reported_once_without_claim_extraction_warning(self):
        cfg, http, llm = make({"europepmc": (503, "unavailable")})
        r = run_target_agent(target="PKZ", disease="fictional lung disease", run_id="run_test_006",
                             cfg=cfg, http=http, llm=llm)

        self.assertEqual(r["status"], "partial")
        self.assertEqual(validate_report(r), [])
        self.assertEqual(sum("Europe PMC:" in w for w in r["warnings"]), 1)
        self.assertFalse(any("No verified literature claims" in w for w in r["warnings"]))

    def test_no_llm_degrades_gracefully(self):
        cfg, http, _ = make(llm=None)
        cfg.groq_api_key = ""
        r = run_target_agent(target="PKZ", disease="fictional lung disease", run_id="run_test_004", cfg=cfg, http=http)
        self.assertEqual(r["status"], "partial")
        self.assertEqual(validate_report(r), [])
        self.assertTrue(any("LLM unavailable" in w for w in r["warnings"]))
        self.assertIn("Narrative synthesis was unavailable", r["summary"])
        self.assertFalse(any(e["source"].startswith("PubMed") for e in r["evidence"]))

    def test_objective_only_uses_llm_to_parse(self):
        cfg, http, llm = make()
        r = run_target_agent("Find inhibitors for PKZ in fictional lung disease", run_id="run_test_005", cfg=cfg, http=http, llm=llm)
        self.assertEqual(r["target"]["uniprot_id"], "P99999")
        self.assertEqual(r["disease"]["name"], "fictional lung disease")

    def test_cache_prevents_repeat_calls(self):
        cfg, http, llm = make()
        run_target_agent(target="PKZ", disease="fictional lung disease", run_id="a", cfg=cfg, http=http, llm=llm, write=False)
        n = len(http.session.calls)
        run_target_agent(target="PKZ", disease="fictional lung disease", run_id="b", cfg=cfg, http=http, llm=llm, write=False)
        self.assertEqual(len(http.session.calls), n)


if __name__ == "__main__":
    unittest.main()
