# MolecuLens: Molecule Agent

The Molecule Agent retrieves small-molecule candidates for a protein target.
It resolves the target in ChEMBL using the UniProt accession, retrieves
associated activity records, deduplicates compounds, and enriches their names
and PubChem CIDs using PubChem.

## Role in the integrated workflow

```text
Target Agent ──┬──> Literature Agent (runs in parallel)
               └──> Molecule Agent ──> Prediction Agent (when supported)
```

In the integrated workflow, the Target Agent supplies the resolved target and
disease. The Molecule Agent passes its candidate list to the Prediction Agent.
The integrated run saves the Molecule Agent result as `molecule_agent.json` in
the timestamped run directory under `outputs/integrated/`.

## Run

From the repository root, run the full workflow:

```bash
python main.py examples/requests/all_agents.json
```

To run the Molecule Agent's standalone demonstration:

```bash
python -m agents.molecule_agent.molecule_agent
```

The standalone script defaults to BACE1. To switch the standalone demo to DPP4,
change `selected_target` in `molecule_agent.py`. The integrated workflow instead
uses the target resolved from its JSON request.

The standalone result is printed and saved to:

```text
agents/molecule_agent/outputs/<target>_molecule_output.json
agents/molecule_agent/outputs/history/<target>_<run_id>.json
```

## Input and output

The `molecule_agent(target_data)` function accepts a dictionary with the
following fields:

```json
{
  "disease": {
    "name": "Alzheimer's Disease"
  },
  "target": {
    "name": "BACE1",
    "gene_symbol": "BACE1",
    "uniprot_id": "P56817",
    "target_type": "protein"
  }
}
```

It returns a `MoleculeAgent` JSON object with the target and disease, candidate
molecules, a run ID, status, and provenance. Each candidate includes a name,
ChEMBL ID, PubChem CID when available, SMILES, and source.

## Data sources and limitations

- ChEMBL is used to resolve the target and retrieve activity records.
- PubChem is used to look up compound names and CIDs from SMILES.
- The agent requests activity data and considers up to 100 records, returning
  at most 10 unique compounds that have usable SMILES and can be retrieved.
- The candidates are not ranked by potency in this agent. Prediction is a
  separate downstream step and currently only supports BACE1 and DPP4.
- Both services require network access. No API key is required for the current
  public endpoints.

Install the shared project dependencies from the repository root:

```bash
python -m pip install -r requirements.txt
```
