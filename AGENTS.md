# MolecuLens Agents

This guide explains how to set up and run the Literature Agent and Biology/Target
Agent from the MolecuLens repository root on Windows PowerShell. The agents use
separate environment files and may use different API credentials.

## Agent directories

```text
MolecuLens/
|-- agents/
|   |-- literature_agent/
|   |   |-- __init__.py
|   |   |-- literature_agent.py
|   |   |-- run_live.py
|   |   |-- tools.py
|   |   |-- .env.example
|   |   |-- requirements.txt
|   |   `-- tests/
|   |       `-- test_literature_agent.py
|   `-- target_agent/
|       |-- __init__.py
|       |-- __main__.py
|       |-- config.py
|       |-- evidence.py
|       |-- http_client.py
|       |-- langgraph_node.py
|       |-- literature.py
|       |-- llm.py
|       |-- pipeline.py
|       |-- prompts.py
|       |-- schema.py
|       |-- synthesis.py
|       |-- util.py
|       |-- .env.example
|       |-- README.md
|       |-- requirements.txt
|       |-- sources/
|       |   |-- __init__.py
|       |   |-- chembl.py
|       |   |-- europepmc.py
|       |   |-- kegg.py
|       |   |-- opentargets.py
|       |   |-- pubchem.py
|       |   `-- uniprot.py
|       `-- tests/
|           |-- __init__.py
|           |-- fakes.py
|           `-- test_target_agent.py
|-- outputs/                       # Generated agent reports
|-- main.py
|-- requirements.txt
|-- README.md
`-- AGENTS.md
```

Local `.env` files, virtual environments, Python caches, and test caches are
omitted from this source tree. Run commands from the repository root, the
directory containing `agents/`.

## Initial setup

Install both agents' dependencies. You can install them into one active virtual
environment, or install each requirements file into its own environment.

```powershell
python -m pip install -r agents\literature_agent\requirements.txt
python -m pip install -r agents\target_agent\requirements.txt
```

Create each agent's local environment file:

```powershell
Copy-Item agents\literature_agent\.env.example agents\literature_agent\.env
Copy-Item agents\target_agent\.env.example agents\target_agent\.env
```

Edit the files and provide the appropriate API key(s):

```powershell
notepad agents\literature_agent\.env
notepad agents\target_agent\.env
```

The Literature Agent reads `agents\literature_agent\.env`; the Target Agent reads
`agents\target_agent\.env`. Keep real credentials in these ignored `.env` files,
not in `.env.example` or source control.

### Literature Agent environment variables

| Variable | Purpose |
|---|---|
| `GROQ_API_KEY` | Groq key used by the Literature Agent (required). |
| `GROQ_MODEL` | Optional Groq model override; otherwise the agent selects an available model. |
| `NCBI_EMAIL` | Optional contact email for NCBI requests. |
| `NCBI_API_KEY` | Optional NCBI API key. |

### Target Agent environment variables

| Variable | Purpose |
|---|---|
| `GROQ_API_KEY` | Groq key used by the Target Agent (required for LLM features). |
| `GROQ_MODEL` | Model name; defaults to `openai/gpt-oss-120b`. |
| `CONTACT_EMAIL` | Optional contact email sent in the NCBI/EBI User-Agent. |
| `ORGANISM_ID` | NCBI taxonomy ID; defaults to `9606` (human). |
| `MAX_PAPERS` | Maximum literature papers; defaults to `10`. |
| `MAX_LIGANDS` | Maximum ligands; defaults to `8`. |
| `MAX_PATHWAYS` | Maximum pathways; defaults to `8`. |
| `CACHE_DIR` | API/LLM cache directory. |
| `OUTPUT_DIR` | Report output directory; defaults to `outputs`. |

## Run the Literature Agent

### Basic command

```powershell
python -m agents.literature_agent.run_live "EGFR" "non-small cell lung cancer"
```

The source list is an optional third positional argument. Available sources are
`chembl`, `pubmed`, and `europepmc`; the default is all three.

```powershell
# Use all sources explicitly
python -m agents.literature_agent.run_live "EGFR" "non-small cell lung cancer" "chembl,pubmed,europepmc"

# Use ChEMBL only
python -m agents.literature_agent.run_live "EGFR" "non-small cell lung cancer" "chembl"

# Use PubMed only
python -m agents.literature_agent.run_live "EGFR" "non-small cell lung cancer" "pubmed"

# Use Europe PMC only
python -m agents.literature_agent.run_live "EGFR" "non-small cell lung cancer" "europepmc"

# Use ChEMBL and PubMed
python -m agents.literature_agent.run_live "EGFR" "non-small cell lung cancer" "chembl,pubmed"

# Use ChEMBL and Europe PMC
python -m agents.literature_agent.run_live "EGFR" "non-small cell lung cancer" "chembl,europepmc"

# Use PubMed and Europe PMC
python -m agents.literature_agent.run_live "EGFR" "non-small cell lung cancer" "pubmed,europepmc"
```

Save to a specific JSON file with `--out`:

```powershell
python -m agents.literature_agent.run_live "EGFR" "non-small cell lung cancer" --out outputs\egfr_literature.json
```

If `--out` is omitted, a dated filename containing the agent name and query is
generated in `outputs\`. View CLI usage:

```powershell
python -m agents.literature_agent.run_live --help
```

## Run the Biology/Target Agent

### Specify a target and disease

The gene symbol is optional:

```powershell
python -m agents.target_agent --target "EGFR" --gene EGFR --disease "non-small cell lung cancer"
python -m agents.target_agent --target "EGFR" --disease "non-small cell lung cancer"
python -m agents.target_agent --gene EGFR --disease "non-small cell lung cancer"
```

### Give a free-text objective

The Target Agent uses its configured LLM to parse the target and disease:

```powershell
python -m agents.target_agent --objective "Find small-molecule inhibitors for EGFR in non-small cell lung cancer"
```

### Optional Target Agent flags

```powershell
# Also print the complete report to the console
python -m agents.target_agent --target EGFR --disease "non-small cell lung cancer" --print

# Bypass the API cache for this run
python -m agents.target_agent --target EGFR --disease "non-small cell lung cancer" --no-cache

# Choose an output directory (this option takes a directory, not a filename)
python -m agents.target_agent --target EGFR --disease "non-small cell lung cancer" --out outputs

# Set a custom run ID
python -m agents.target_agent --target EGFR --disease "non-small cell lung cancer" --run-id egfr_lung_cancer_01

# View all CLI flags
python -m agents.target_agent --help
```

The Target Agent normally writes to `OUTPUT_DIR` from its `.env` (default
`outputs\`). Its report filename contains a dated run ID, the agent name, and
sanitized target/disease labels.

## Run both agents

Run them sequentially from the repository root. Each loads its own `.env` and
writes a separate report under `outputs\`:

```powershell
python -m agents.literature_agent.run_live "EGFR" "non-small cell lung cancer"
python -m agents.target_agent --target "EGFR" --gene EGFR --disease "non-small cell lung cancer"
```

Typical paired filenames look like:

```text
outputs\run_2026_10_04_001_literature_agent_egfr_non_small_cell_lung_cancer.json
outputs\run_2026_10_04_001_target_agent_egfr_non_small_cell_lung_cancer.json
```

The run counters are maintained independently by each agent.

## Tests

Run the offline agent test suites from the repository root:

```powershell
python -m pytest agents\literature_agent\tests
python -m unittest discover -s agents\target_agent\tests
```
