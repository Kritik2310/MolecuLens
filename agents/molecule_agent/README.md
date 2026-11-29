# Molecule Agent

The Molecule Agent identifies candidate small molecules associated with a disease-related biological target.

It receives structured target information from the **Target Agent**, searches **ChEMBL** for the corresponding target and associated molecular activity data, and enriches the retrieved molecules with identifiers from **PubChem**.

The agent returns a structured JSON response containing the candidate molecules and their chemical information.

---

## 1. Role in the Overall System

The Molecule Agent is part of the EvoDrug multi-agent drug discovery pipeline.

```text
Literature Agent
       ↓
Target Agent
       ↓
Molecule Agent
       ↓
Prediction Agent
       ↓
Evidence Agent
       ↓
Critic Agent
       ↓
Evaluator Agent
```

The Molecule Agent is responsible for generating the initial set of candidate molecules. Downstream agents can then evaluate these candidates for properties such as activity, evidence, and suitability.

---

## 2. Input

The Molecule Agent receives the output of the Target Agent.

The important fields required are:

```json
{
    "disease": {
        "name": "Disease Name"
    },
    "target": {
        "name": "Target Name",
        "gene_symbol": "GENE_SYMBOL",
        "uniprot_id": "UNIPROT_ID",
        "target_type": "protein"
    }
}
```

The `uniprot_id` and target name are used to identify the corresponding target in ChEMBL.

---

## 3. Implementation Workflow

### Step 1: Receive Target Agent Output

The `molecule_agent()` function accepts the Target Agent JSON as `target_data`.

It extracts:

* Disease information
* Target name
* Gene symbol
* UniProt ID
* Target type

---

### Step 2: Find the ChEMBL Target

The function `find_chembl_target()` queries the ChEMBL Target API.

Endpoint:

```text
https://www.ebi.ac.uk/chembl/api/data/target.json
```

The search uses the target's UniProt accession:

```text
UniProt ID → ChEMBL Target
```

For the current EGFR test case:

```text
UniProt: P00533
Target: Epidermal growth factor receptor
        ↓
ChEMBL: CHEMBL203
```

The function verifies the target name and returns the ChEMBL target ID.

---

### Step 3: Retrieve Molecular Activity Data

The function `get_candidate_molecules()` queries the ChEMBL Activity API using the identified ChEMBL target.

Endpoint:

```text
https://www.ebi.ac.uk/chembl/api/data/activity.json
```

The activity records provide information such as:

* ChEMBL molecule ID
* Canonical SMILES
* Target association

The implementation currently retrieves activity records and removes duplicate molecules using their ChEMBL IDs.

---

### Step 4: Select Candidate Molecules

The implementation currently collects up to **10 unique candidate molecules** for the MVP.

The value `10` is an implementation/testing limit, not a scientific requirement.

The current process is:

```text
ChEMBL activity records
        ↓
Remove duplicate molecules
        ↓
Select up to 10 unique molecules
```

The current implementation does not rank candidates by potency or another biological score. Candidate evaluation is intended to be handled by downstream agents.

---

### Step 5: Enrich Molecules Using PubChem

For each candidate molecule, its SMILES is sent to the PubChem PUG REST API.

Endpoint:

```text
https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/smiles/property/Title,IUPACName/JSON
```

PubChem is used to obtain:

* PubChem CID
* Molecule name

This provides additional chemical identification information that may not always be available directly from the ChEMBL activity record.

---

### Step 6: Construct Molecule Agent Output

After retrieving and enriching the molecules, `molecule_agent()` constructs the final structured JSON.

The output contains:

* Agent information
* Run ID
* Status
* Objective
* Disease
* Target
* Candidate molecules
* Provenance

---

## 4. Output

The Molecule Agent follows this output structure:

```json
{
    "agent": "MoleculeAgent",
    "run_id": "run_2026_10_02_001",
    "status": "success",

    "objective": "Find candidate small molecules that may interact with the identified disease-associated target.",

    "disease": {
        "name": "Disease Name"
    },

    "target": {
        "name": "Target Name",
        "gene_symbol": "GENE_SYMBOL",
        "uniprot_id": "UNIPROT_ID",
        "target_type": "protein"
    },

    "candidate_molecules": [
        {
            "name": "Molecule Name",
            "chembl_id": "CHEMBL_ID",
            "pubchem_cid": "PUBCHEM_CID",
            "smiles": "CANONICAL_SMILES",
            "source": "ChEMBL"
        }
    ],

    "provenance": {
        "source": "ChEMBL"
    }
}
```

---

## 5. Candidate Molecule Fields

Each candidate molecule contains:

| Field         | Description                         |
| ------------- | ----------------------------------- |
| `name`        | Chemical name obtained from PubChem |
| `chembl_id`   | ChEMBL identifier                   |
| `pubchem_cid` | PubChem compound identifier         |
| `smiles`      | Canonical SMILES representation     |
| `source`      | Source database                     |

---

## 6. Project Structure

```text
agents/
└── molecule_agent/
    ├── molecule_agent.py
    ├── requirements.txt
    ├── README.md
    └── tests/
```

### `molecule_agent.py`

Contains the complete Molecule Agent implementation, including:

* ChEMBL target identification
* ChEMBL activity retrieval
* Duplicate removal
* PubChem enrichment
* Final JSON construction

### `requirements.txt`

Contains the Python dependencies required to run the Molecule Agent.

### `tests/`

Contains tests for validating the Molecule Agent implementation.

---

## 7. Installation

Navigate to the Molecule Agent directory:

```bash
cd agents/molecule_agent
```

Install the required dependencies:

```bash
pip install -r requirements.txt
```

---

## 8. Running the Agent

Run:

```bash
python molecule_agent.py
```

The current implementation contains a sample Target Agent input using EGFR for testing.

The script prints:

1. Target name
2. Disease name
3. ChEMBL target ID
4. Number of candidate molecules
5. Final Molecule Agent JSON

---

## 9. Current Test Case

The current test uses:

```text
Target: Epidermal growth factor receptor
Gene: EGFR
UniProt: P00533
ChEMBL Target: CHEMBL203
```

The agent successfully retrieves unique candidate molecules and enriches them with PubChem identifiers.

---

## 10. Data Sources

### ChEMBL

Used for:

* Target identification
* Target-associated activity records
* ChEMBL molecule identifiers
* Canonical SMILES

### PubChem

Used for:

* PubChem compound identifiers
* Molecule names

---

## 11. Current Limitations

The current implementation is an MVP and has several areas for improvement:

* Candidate molecules are not currently ranked by potency.
* The number of candidates is currently limited to 10.
* Error handling for unavailable PubChem records can be improved.
* Target matching currently uses the target name together with the UniProt ID.
* The run ID and retrieval timestamp are currently hard-coded.
* Pagination can be added to retrieve a larger number of ChEMBL activity records.

These improvements can be introduced as the Molecule Agent is integrated with the downstream Prediction, Evidence, Critic, and Evaluator Agents.

---

## 12. Future Integration

Once the Target Agent is connected, the hard-coded test input in `molecule_agent.py` will be replaced by the actual Target Agent output.

The resulting candidate molecules will then be passed to the Prediction Agent for further evaluation.

```text
Target Agent Output
        ↓
Molecule Agent
        ↓
Candidate Molecules
        ↓
Prediction Agent
        ↓
Evidence Agent
        ↓
Critic Agent
        ↓
Evaluator Agent
```
## 13. Terminology & Quick Reference

This section explains the commonly used biological, chemical, and technical terms in the Molecule Agent.

| Term                   | Meaning                                                                                                                                           |
| ---------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Disease**            | The medical condition for which potential drug candidates are being investigated.                                                                 |
| **Target**             | A biological molecule, usually a protein, that a drug or candidate molecule is intended to interact with.                                         |
| **Gene Symbol**        | A short standardized name used to identify a gene. For example, `EGFR` is the gene symbol for the epidermal growth factor receptor gene.          |
| **UniProt**            | A biological database that provides information about proteins and their functions.                                                               |
| **UniProt ID**         | A unique identifier assigned to a protein in UniProt. For example, `P00533` identifies the human epidermal growth factor receptor (EGFR) protein. |
| **ChEMBL**             | A database containing information about drug-like molecules, biological targets, and experimentally measured molecular activities.                |
| **ChEMBL Target ID**   | A unique identifier assigned to a biological target in ChEMBL. For example, `CHEMBL203` represents the epidermal growth factor receptor target.   |
| **ChEMBL Molecule ID** | A unique identifier assigned to a molecule in ChEMBL.                                                                                             |
| **Activity**           | Experimental information describing how a molecule interacts with a particular biological target.                                                 |
| **SMILES**             | A text-based representation of a molecule's chemical structure.                                                                                   |
| **Canonical SMILES**   | A standardized representation of a molecule's structure that provides a consistent way to represent the same molecule.                            |
| **PubChem**            | A chemical database maintained by the National Center for Biotechnology Information (NCBI), containing information about chemical compounds.      |
| **PubChem CID**        | A unique numerical identifier assigned to a compound in PubChem.                                                                                  |
| **API**                | Application Programming Interface. It allows one software application to request data or services from another application or database.           |
| **Candidate Molecule** | A molecule retrieved by the Molecule Agent for further evaluation by downstream agents.                                                           |
| **Provenance**         | Information that records where the retrieved data came from and, eventually, when it was obtained.                                                |
| **Target Agent**       | The preceding agent in the pipeline that identifies a disease-associated biological target and provides its information to the Molecule Agent.    |
| **Molecule Agent**     | The agent responsible for retrieving candidate molecules associated with the identified biological target.                                        |

### How the Terminology Connects

The Molecule Agent uses information from the Target Agent to identify and retrieve candidate molecules.

```text
Disease
   ↓
Biological Target
   ↓
UniProt ID
   ↓
ChEMBL Target
   ↓
ChEMBL Activity Records
   ↓
Candidate Molecules
   ↓
SMILES
   ↓
PubChem CID + Molecule Name
```

### Example

For the current EGFR test case:

```text
Disease
    ↓
Epidermal growth factor receptor disease

Target
    ↓
Epidermal growth factor receptor

Gene Symbol
    ↓
EGFR

UniProt ID
    ↓
P00533

ChEMBL Target ID
    ↓
CHEMBL203

Candidate Molecule
    ↓
CHEMBL Molecule ID
    ↓
SMILES
    ↓
PubChem CID + Name
```

This relationship allows the Molecule Agent to connect biological target information with chemical compound information from external databases.
