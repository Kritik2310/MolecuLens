# MolecuLens — Molecule Agent

The Molecule Agent retrieves chemical compounds associated with a biological protein target, validates them and automatically replaces candidates that fail mandatory checks. It uses **ChEMBL**, **PubChem** and **RDKit** to produce structured, traceable research data.

## 1. Architecture

```mermaid
flowchart TD
    A[Disease and protein target] --> B[Molecule Agent]
    B --> C[ChEMBL: target and activity records]
    C --> D[PubChem: metadata enrichment]
    D --> E[Feedback Evaluator using RDKit]
    E --> F{Evaluation status}
    F -->|FAIL, retry available| G[Exclude failed candidates and retain others]
    G --> B
    F -->|Final FAIL| H[Stop and save failure history]
    F -->|PASS or WARNING| I[Accepted molecules]
    I -->|Standalone CLI| J[Molecule JSON]
    I -->|Integrated CLI| K[Prediction Agent]
    K --> L[Integrated JSON]
    E --> M[Feedback history]
```

### How it works

1. Receive the disease name and protein target information.
2. Resolve the target in ChEMBL and retrieve up to ten unique compound IDs with available experimental activity records.
3. Enrich compound names and identifiers using PubChem where available.
4. Evaluate molecular structures, completeness, properties and experimental evidence.
5. Replace failed candidates and reevaluate, if necessary.
6. Save accepted results and execution history. In integrated mode, pass accepted candidates to the Prediction Agent.

## 2. Setup

Requirements: Python 3, Git, internet access and the `requests` and `rdkit` packages. No LLM API key is required for retrieval or evaluation.

From the repository root, use the existing Python environment or create one (Windows PowerShell):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install requests rdkit
```

For integrated prediction, the Prediction Agent's dependencies and training data in `data/sample/` must also be available. Follow its dependency configuration. These setup commands are not a verified dependency lockfile.

## 3. Quick start

Run these commands from the **MolecuLens repository root**. BACE1 is the default target.

| Command | Purpose |
|---|---|
| `python run_molecule.py` | Molecule retrieval + feedback for BACE1 |
| `python run_molecule.py --target DPP4` | Molecule retrieval + feedback for DPP4 |
| `python run_molecule.py --input test_input.json` | Discovery using external JSON |
| `python run_pipeline.py` | Molecule + feedback + prediction for BACE1 |
| `python run_pipeline.py --target DPP4` | Integrated pipeline for DPP4 |
| `python run_molecule.py --help` | Available CLI arguments |

The CLI (Command Line Interface) scripts handle input and start the existing agent functions; they do not implement new discovery algorithms. The original command `python -m agents.molecule_agent.molecule_agent` runs retrieval only, without automatic feedback.

### Dynamic input

Standalone discovery is not restricted to the predefined targets. Create `test_input.json` in the repository root:

```json
{
  "disease": {
    "name": "Non-small cell lung cancer"
  },
  "target": {
    "name": "Epidermal growth factor receptor",
    "gene_symbol": "EGFR",
    "uniprot_id": "P00533",
    "target_type": "SINGLE PROTEIN"
  }
}
```

```powershell
python run_molecule.py --input test_input.json
```

The accepted result is saved to `agents/molecule_agent/outputs/egfr_molecule_output.json`. The disease name and all four target fields are required. The ChEMBL target ID is resolved automatically. Dynamic discovery currently targets single proteins; integrated prediction requires a compatible trained model.

| Preconfigured target | Disease | UniProt | ChEMBL |
|---|---|---|---|
| BACE1 | Alzheimer's disease | P56817 | CHEMBL4822 |
| DPP4 | Type 2 diabetes | P27487 | CHEMBL284 |

## 4. Feedback and automatic correction

All validation and feedback logic resides in `feedback_evaluator.py`.

| Check | Purpose | Issue status |
|---|---|---|
| Input completeness | Required disease and target fields | FAIL |
| Output structure | Valid candidate list and consistent count | FAIL |
| Candidate completeness | Name, ChEMBL ID, SMILES and source | FAIL |
| Missing metadata | Optional PubChem CID | WARNING |
| SMILES validity | RDKit can parse the molecular structure | FAIL |
| Duplicate detection | Identical canonical SMILES | WARNING |
| Molecular properties | MW, LogP, TPSA and Lipinski screening | WARNING |
| Scientific evidence | Target-matched experimental activity records | FAIL or WARNING |
| Molecular diversity | Morgan fingerprints and Tanimoto similarity (threshold 0.85) | WARNING |

### Scientific evidence

A usable experimental record must match the resolved ChEMBL target and contain an activity type, finite numeric value, units and assay ID. Missing or mismatched evidence fails evaluation; matching records with incomplete measurements produce warnings. Assay and document identifiers are retained for traceability. These checks do not independently verify publications or prove efficacy.

### Retry policy

```mermaid
flowchart LR
    A[Retrieve] --> B[Evaluate]
    B -->|PASS or WARNING| C[Accept]
    B -->|FAIL| D{Retryable and attempts remain?}
    D -->|Yes| E[Retain nonfailed candidates and exclude rejected IDs]
    E --> A
    D -->|No| F[Stop]
```

- **PASS:** All checks pass.
- **WARNING:** No failed checks; accept with recorded warnings.
- **FAIL:** Correct retryable failures, or stop if correction is not possible.

The cycle permits **three total attempts** (initial retrieval plus two retries). Invalid upstream input and handled retrieval errors stop the cycle. A final failure prevents prediction execution. Warnings alone do not trigger replacement.

## 5. Project structure and outputs

```text
MolecuLens/
├── run_molecule.py           # Standalone CLI
├── run_pipeline.py           # Integrated CLI
├── test_input.json           # Optional example input
└── agents/
    └── molecule_agent/
        ├── README.md
        ├── molecule_agent.py       # Retrieval and enrichment
        ├── feedback_evaluator.py   # Evaluation and correction
        ├── integrated_pipeline.py  # Prediction handoff and gating
        └── outputs/
            ├── bace1_molecule_output.json
            ├── history/
            ├── feedback_history/
            │   └── <cycle_id>/
            │       ├── attempt_1.json
            │       └── cycle_summary.json
            └── integrated/
                ├── bace1_integrated_output.json
                ├── history/
                └── failed_runs/
```

Generated filenames vary by target and run. Standalone output contains `run_id`, disease, target, candidate count, candidate molecules, retrieval summary and provenance. Each candidate includes its name, ChEMBL ID, SMILES, source, available PubChem metadata and experimental activity records.

Feedback history stores each executed attempt and its evaluation. Integrated output additionally includes feedback, predictions and a final summary. Failed evaluation cycles are stored separately and do not overwrite the last successful output; check the current execution status before using a saved file.

## 6. Testing results

| Test | Observed result |
|---|---|
| Normal feedback cycle | WARNING, 1 attempt |
| Simulated invalid SMILES | Corrected and accepted in 2 attempts |
| Simulated continuous failure | FAIL after 3 attempts |
| BACE1 integrated pipeline | 10 candidates, 10 predictions, 0 rejected |
| DPP4 integrated pipeline | 10 candidates, 10 predictions, 0 rejected |
| Integrated failure blocking | Prediction Agent not called |
| Standalone and integrated CLI | Successful execution confirmed |
| Dynamic EGFR input | Output file generated successfully |

Both integrated target tests completed with WARNING in one attempt. Simulated failures were injected temporarily for testing; they were not naturally observed retrieval failures. These are functional tests, not scientific validation.

## 7. Limitations

- Retrieval is limited, not exhaustive or potency-ranked; ten candidates is a goal, not a mandatory minimum.
- Dynamic discovery has been tested with EGFR, but other targets may fail. Prediction currently supports BACE1 and DPP4 only.
- Property, duplicate, diversity and incomplete-measurement warnings can be accepted.
- Database association and screening descriptors do not establish safety, selectivity or clinical efficacy.
- Correction is rule-based; saved histories provide traceability, not learning across research runs.

**Resources:** [ChEMBL](https://www.ebi.ac.uk/chembl/) · [PubChem](https://pubchem.ncbi.nlm.nih.gov/) · [RDKit](https://www.rdkit.org/docs/) · [UniProt](https://www.uniprot.org/)
