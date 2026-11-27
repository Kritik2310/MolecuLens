# MolecuLens - Prediction Agent MVP

This is a small, reusable Prediction Agent for the MolecuLens demo.

## Supported demo cases

- Alzheimer's Disease -> BACE1
- Type 2 Diabetes -> DPP4

The input contract is disease-agnostic:

```text
Molecule Agent JSON
        |
        +-- disease
        +-- target
        +-- candidate_molecules[]
                  |
                  +-- name
                  +-- chembl_id
                  +-- pubchem_cid
                  +-- smiles
        |
        v
Prediction Agent
        |
        +-- SMILES validation
        +-- RDKit descriptors
        +-- Morgan fingerprint
        +-- target-specific Random Forest
        +-- prediction + ranking
        |
        v
Prediction JSON
```

## Run

From this folder:

```bash
pip install -r requirements.txt

python -m agents.prediction_agent.agent \
  --input data/sample/molecule_agent_bace1_input.json \
  --output outputs/bace1_prediction_output.json \
  --training-dir data/sample
```

For DPP4:

```bash
python -m agents.prediction_agent.agent \
  --input data/sample/molecule_agent_dpp4_input.json \
  --output outputs/dpp4_prediction_output.json \
  --training-dir data/sample
```

## Important scientific note

The included CSVs use **synthetic demonstration labels** solely to make the MVP runnable end-to-end. They are NOT BACE1/DPP4 biological activity data.

For the research version, replace them with consistently processed ChEMBL target-specific activity data, document the activity definition/threshold, and re-evaluate the models.

The output is computational candidate prioritization, not a claim of clinical efficacy or drug effectiveness.
