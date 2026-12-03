# MolecuLens: Biology/Target Agent

Standalone agent that profiles a drug target and writes one JSON report (`Biology/TargetAgent` format).
Free APIs only (UniProt, ChEMBL, PubChem, KEGG, Open Targets, Europe PMC) plus the Groq API for the LLM steps.

## Setup
```bash
python -m pip install -r agents/target_agent/requirements.txt
copy agents/target_agent/.env.example agents/target_agent/.env
# Add your GROQ_API_KEY to agents/target_agent/.env
```
`GROQ_MODEL` defaults to `openai/gpt-oss-120b`; override it in `.env` to select another
currently available Groq model. Check Groq's model deprecations when a configured model
returns `model_not_found`.

## Run
```bash
python -m agents.target_agent --target "EGFR" --gene EGFR --disease "non-small cell lung cancer"
python -m agents.target_agent --objective "Find small-molecule inhibitors for EGFR in non-small cell lung cancer"
```
Output goes to `outputs/<run_id>_target_agent_<target>_<disease>.json` (for example,
`outputs/run_2026_10_04_001_target_agent_egfr_non_small_cell_lung_cancer.json`).
Target and disease labels are sanitized for filenames.
Add `--print` to echo the JSON, `--no-cache` to force fresh API calls.

From Python: `from target_agent import run_target_agent; report = run_target_agent(target="EGFR", disease="...")`.
For LangGraph later: `graph.add_node("target_agent", target_agent_node)` (from `target_agent.langgraph_node`).

## Pipeline
1. **Spec**: use `--target/--gene/--disease`, or let the LLM parse `--objective`.
2. **UniProt**: resolve the target (accession, gene, organism, function, PDB ids, Reactome/KEGG links).
3. **Pathways**: Reactome (from UniProt) and KEGG.
4. **ChEMBL**: drug mechanisms, approved/clinical drugs, most potent measured compounds; canonical SMILES and PubChem CIDs via InChIKey when available.
5. **Open Targets**: disease description and top associated targets.
6. **Europe PMC**: search, then the LLM extracts claims from abstracts.
7. **Synthesis**: the LLM writes mechanisms, pathway roles, relationships, uncertainties and summary.
8. **Assembly**: code validates ids, computes every confidence number, and checks the schema before writing.

## Grounding rules (why you can trust the numbers)
- Every literature claim needs a quote that exists verbatim in the abstract. Otherwise it is dropped.
- LLM output that cites an evidence id not in the store is dropped; items left with no evidence are removed.
- Relationship predicates are limited to a fixed list.
- **Confidences are computed in code, never by the LLM.** Evidence: curated database 0.90; literature = study type
  (clinical 0.85, in vivo 0.75, in vitro 0.65, review 0.60, computational 0.50, unclear 0.40) x directness
  (direct 1.0, indirect 0.8). Open Targets evidence uses its association score. Mechanism and relationship
  confidence combine their supporting evidence as 1 - prod(1 - c), capped at 0.95.
  These are heuristic scores for ranking evidence, not probabilities. Weights are in `evidence.py`.
- Only evidence that something cites appears in `evidence`.

## Status and warnings
`success` = all sources worked. `partial` = something failed or was missing (see the extra `warnings` list, added only
when non-empty). `failed` = the target could not be resolved. An unavailable source never stops the run.

## Notes and limits
- `prevalence` is always `null`: none of the free sources used here returns a reliable figure.
- Literature comes from Europe PMC (it indexes PubMed), so evidence ids look like `PubMed:<pmid>`. Semantic Scholar is not used.
- `provenance` also lists `versions` (ChEMBL release, Groq model) for reproducibility. API responses and LLM replies are cached in `.cache/moleculens`.
- Disease matching to Open Targets takes its top search hit; check `disease.description` if your disease name is unusual.

## Tests
`python -m unittest discover -s agents/target_agent/tests` (offline, uses fake APIs and a fake LLM).
