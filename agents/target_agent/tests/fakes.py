"""Offline fakes: a scripted HTTP session and a scripted LLM. Data is made up for testing."""
import json

ABSTRACT = (
    "Protein Kinase Z is overexpressed in Fictional Lung Disease tissue samples. "
    "Inhibition of Protein Kinase Z reduced proliferation markers in a cell line model. "
    "These findings suggest that PKZ is a candidate therapeutic target in this disease."
)
QUOTE_OK = "Inhibition of Protein Kinase Z reduced proliferation markers in a cell line model."

UNIPROT = {"results": [{
    "primaryAccession": "P99999", "uniProtkbId": "PKZ_HUMAN",
    "organism": {"scientificName": "Homo sapiens"},
    "proteinDescription": {"recommendedName": {"fullName": {"value": "Protein kinase Z"}}},
    "genes": [{"geneName": {"value": "PKZ"}}],
    "comments": [
        {"commentType": "FUNCTION", "texts": [{"value": "Kinase that phosphorylates substrate S and drives cell proliferation signalling."}]},
        {"commentType": "DISEASE", "disease": {"diseaseId": "Fictional lung disease", "acronym": "FLD",
                                              "description": "A made-up lung disease used for testing.",
                                              "diseaseCrossReference": {"database": "MIM", "id": "100000"}}},
    ],
    "uniProtKBCrossReferences": [
        {"database": "PDB", "id": "9AAA", "properties": [{"key": "Resolution", "value": "2.60 A"}]},
        {"database": "PDB", "id": "9BBB", "properties": [{"key": "Resolution", "value": "1.80 A"}]},
        {"database": "Reactome", "id": "R-HSA-000001", "properties": [{"key": "PathwayName", "value": "Test signalling cascade"}]},
        {"database": "KEGG", "id": "hsa:99999"},
    ],
}]}

CHEMBL_TARGET = {"targets": [{"target_chembl_id": "CHEMBL9999", "target_type": "SINGLE PROTEIN", "pref_name": "Protein kinase Z"}]}
CHEMBL_MECH = {"mechanisms": [{"molecule_chembl_id": "CHEMBL111", "mechanism_of_action": "Protein kinase Z inhibitor", "action_type": "INHIBITOR"}]}
CHEMBL_ACT = {"page_meta": {"total_count": 321}, "activities": [
    {"molecule_chembl_id": "CHEMBL222", "pchembl_value": "9.1", "standard_type": "IC50", "standard_value": "0.8", "standard_units": "nM"}]}
CHEMBL_MOL = {"molecules": [
    {"molecule_chembl_id": "CHEMBL111", "pref_name": "TESTINIB", "max_phase": "4.0", "molecule_structures": {
        "standard_inchi_key": "AAAAAAAAAAAAAA-BBBBBBBBBB-C", "canonical_smiles": "CCO"}},
    {"molecule_chembl_id": "CHEMBL222", "pref_name": None, "max_phase": None, "molecule_structures": {
        "standard_inchi_key": "DDDDDDDDDDDDDD-EEEEEEEEEE-F"}}]}

OT_SEARCH = {"data": {"search": {"hits": [{"id": "EFO_0000001", "name": "fictional lung disease", "description": "x"}]}}}
OT_DISEASE = {"data": {"disease": {"id": "EFO_0000001", "name": "fictional lung disease",
                                   "description": "Fictional lung disease is a made-up condition of the airways. It is used only for software tests.",
                                   "associatedTargets": {"count": 2, "rows": [
                                       {"score": 0.91, "target": {"approvedSymbol": "OTHER1"}},
                                       {"score": 0.62, "target": {"approvedSymbol": "PKZ"}}]}}}}

EPMC = {"resultList": {"result": [
    {"pmid": "111", "title": "PKZ in fictional lung disease", "abstractText": ABSTRACT, "pubYear": "2022",
     "journalTitle": "J Test", "pubTypeList": {"pubType": ["Journal Article"]}}]}}


class FakeResponse:
    def __init__(self, code, body):
        self.status_code = code
        self.text = body if isinstance(body, str) else json.dumps(body)
        self.headers = {}


class FakeSession:
    """Routes URLs to canned responses. `overrides` maps a URL substring to (status, body)."""
    def __init__(self, overrides=None):
        self.overrides, self.calls, self.headers = overrides or {}, [], {}

    def request(self, method, url, params=None, json=None, headers=None, timeout=None):
        self.calls.append((method, url))
        for frag, (code, body) in self.overrides.items():
            if frag in url:
                return FakeResponse(code, body)
        if "rest.uniprot.org" in url: return FakeResponse(200, UNIPROT)
        if url.endswith("status.json"): return FakeResponse(200, {"chembl_db_version": "ChEMBL_TEST"})
        if "/target.json" in url: return FakeResponse(200, CHEMBL_TARGET)
        if "/mechanism.json" in url: return FakeResponse(200, CHEMBL_MECH)
        if "/activity.json" in url: return FakeResponse(200, CHEMBL_ACT)
        if "/molecule.json" in url: return FakeResponse(200, CHEMBL_MOL)
        if "pubchem" in url: return FakeResponse(200, {"IdentifierList": {"CID": [4242]}})
        if "rest.kegg.jp/link" in url: return FakeResponse(200, "hsa:99999\tpath:hsa04999\n")
        if "rest.kegg.jp/list" in url: return FakeResponse(200, "path:hsa04999\tTest KEGG pathway - Homo sapiens (human)\n")
        if "opentargets" in url:
            return FakeResponse(200, OT_SEARCH if "search(" in json["query"] else OT_DISEASE)
        if "europepmc" in url: return FakeResponse(200, EPMC)
        return FakeResponse(404, "not found")


class FakeLLM:
    """Pretends to be Groq. Includes deliberate bad output to prove the guards work."""
    def __init__(self):
        self.calls = 0

    def complete_json(self, system, user, max_tokens=2000, attempts=3):
        self.calls += 1
        p = json.loads(user)
        if "objective" in p:
            return {"target_name": "Protein kinase Z", "gene_symbol": "PKZ", "disease": "fictional lung disease"}
        if "papers" in p:
            return {"claims": [
                {"pmid": "111", "claim": "Inhibiting PKZ reduces proliferation in cells.", "quote": QUOTE_OK,
                 "study_type": "in vitro", "directness": "direct"},
                {"pmid": "111", "claim": "PKZ cures the disease in patients.",
                 "quote": "PKZ inhibitors cured every patient in a clinical trial of the disease.",  # fabricated
                 "study_type": "clinical", "directness": "direct"},
            ]}
        if "evidence" in p:
            lit = next((e["id"] for e in p["evidence"] if e["source"].startswith("PubMed")), None)
            if lit is None:
                return {"mechanisms": [], "pathway_roles": [], "relationships": [],
                        "uncertainties": [], "summary": "No literature evidence was available."}
            chem = next((e["id"] for e in p["evidence"] if e["source"].startswith("ChEMBL")), lit)
            react = next(e["id"] for e in p["evidence"] if e["source"].startswith("Reactome"))
            return {
                "mechanisms": [{"mechanism": "Inhibiting PKZ reduces proliferation.", "evidence_ids": [lit, chem, "ev_999"]},
                               {"mechanism": "Unsupported mechanism.", "evidence_ids": ["ev_999"]}],
                "pathway_roles": [{"pathway_id": "R-HSA-000001", "role": "PKZ acts in this cascade.", "evidence_ids": [react, lit]}],
                "relationships": [{"subject": "PKZ", "predicate": "overexpressed in", "object": "fictional lung disease", "evidence_ids": [lit]},
                                  {"subject": "PKZ", "predicate": "cures", "object": "disease", "evidence_ids": [lit]}],
                "uncertainties": ["Only one paper supports the in vitro effect."],
                "summary": "PKZ is a candidate target for the fictional disease. Evidence is preclinical.",
            }
        raise AssertionError("unexpected prompt")
