# MolecuLens

MolecuLens includes two command-line agents for profiling drug targets and
literature. Run all commands below from the repository root (the folder containing
`agents/`) in Windows PowerShell.

## Project structure

```text
MolecuLens/
|-- agents/
|   |-- literature_agent/
|   |   |-- __init__.py
|   |   |-- literature_agent.py       # Literature LangGraph workflow
|   |   |-- run_live.py               # Literature Agent CLI
|   |   |-- tools.py                  # ChEMBL, PubMed, Europe PMC clients
|   |   |-- .env.example
|   |   |-- requirements.txt
|   |   `-- tests/
|   |       `-- test_literature_agent.py
|   `-- target_agent/
|       |-- __init__.py
|       |-- __main__.py               # Biology/Target Agent CLI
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
|-- outputs/                           # Generated reports (created on first run)
|-- main.py
|-- requirements.txt
`-- README.md
```

Local `.env` files, virtual environments, caches, and generated reports are not
part of the source tree and are ignored by Git.

## Setup

Install the dependencies for both agents into the active Python environment. You
can use a shared virtual environment or install the requirements into separate
environments:

```powershell
python -m pip install -r agents\literature_agent\requirements.txt
python -m pip install -r agents\target_agent\requirements.txt
```

Create each agent's environment file from its example:

```powershell
Copy-Item agents\literature_agent\.env.example agents\literature_agent\.env
Copy-Item agents\target_agent\.env.example agents\target_agent\.env
notepad agents\literature_agent\.env
notepad agents\target_agent\.env
```

Each agent reads its own `.env`, so they can use different API keys. Add your
credentials to the corresponding local `.env` file. Do not put real credentials
in `.env.example` or commit them to GitHub.

### Literature Agent environment

| Variable | Purpose |
|---|---|
| `GROQ_API_KEY` | Groq API key used by the Literature Agent (required). |
| `GROQ_MODEL` | Optional Groq model override; otherwise the agent selects an available model. |
| `NCBI_EMAIL` | Optional contact email for NCBI requests. |
| `NCBI_API_KEY` | Optional NCBI API key. |

### Biology/Target Agent environment

| Variable | Purpose |
|---|---|
| `GROQ_API_KEY` | Groq API key used by the Target Agent (needed for LLM features). |
| `GROQ_MODEL` | Groq model name; defaults to `openai/gpt-oss-120b`. |
| `CONTACT_EMAIL` | Optional contact email sent in the NCBI/EBI User-Agent. |
| `ORGANISM_ID` | NCBI taxonomy ID; defaults to `9606` (human). |
| `MAX_PAPERS` | Maximum literature papers; defaults to `10`. |
| `MAX_LIGANDS` | Maximum ligands; defaults to `8`. |
| `MAX_PATHWAYS` | Maximum pathways; defaults to `8`. |
| `CACHE_DIR` | API and LLM response cache directory. |
| `OUTPUT_DIR` | Report directory; defaults to `outputs`. |

## Run the Literature Agent

Basic run (uses ChEMBL, PubMed, and Europe PMC):

```powershell
python -m agents.literature_agent.run_live "EGFR" "non-small cell lung cancer"
```

The optional third positional argument selects sources. Available sources are
`chembl`, `pubmed`, and `europepmc`:

```powershell
# All sources
python -m agents.literature_agent.run_live "EGFR" "non-small cell lung cancer" "chembl,pubmed,europepmc"

# One source
python -m agents.literature_agent.run_live "EGFR" "non-small cell lung cancer" "chembl"
python -m agents.literature_agent.run_live "EGFR" "non-small cell lung cancer" "pubmed"
python -m agents.literature_agent.run_live "EGFR" "non-small cell lung cancer" "europepmc"

# Two sources
python -m agents.literature_agent.run_live "EGFR" "non-small cell lung cancer" "chembl,pubmed"
python -m agents.literature_agent.run_live "EGFR" "non-small cell lung cancer" "chembl,europepmc"
python -m agents.literature_agent.run_live "EGFR" "non-small cell lung cancer" "pubmed,europepmc"
```

Use `--out` to write to a specific JSON file instead of the automatically named
report:

```powershell
python -m agents.literature_agent.run_live "EGFR" "non-small cell lung cancer" --out outputs\egfr_literature.json
```

The terminal shows a short running message and a completion message with the report
path. Detailed papers, claims, and any source errors are saved in the JSON report.

Show command help:

```powershell
python -m agents.literature_agent.run_live --help
```

## Run the Biology/Target Agent

Give a target and disease. The gene symbol is optional:

```powershell
python -m agents.target_agent --target "EGFR" --gene EGFR --disease "non-small cell lung cancer"
python -m agents.target_agent --target "EGFR" --disease "non-small cell lung cancer"
python -m agents.target_agent --gene EGFR --disease "non-small cell lung cancer"
```

Or pass a free-text objective for the agent's LLM to parse:

```powershell
python -m agents.target_agent --objective "Find small-molecule inhibitors for EGFR in non-small cell lung cancer"
```

Optional flags:

```powershell
# Print the complete report to the console as well as saving it
python -m agents.target_agent --target EGFR --disease "non-small cell lung cancer" --print

# Bypass the API/LLM cache for this run
python -m agents.target_agent --target EGFR --disease "non-small cell lung cancer" --no-cache

# Choose the output directory (this is a directory, not a filename)
python -m agents.target_agent --target EGFR --disease "non-small cell lung cancer" --out outputs

# Assign a custom run ID
python -m agents.target_agent --target EGFR --disease "non-small cell lung cancer" --run-id egfr_lung_cancer_01

# Show command help
python -m agents.target_agent --help
```

The Target Agent saves reports to `OUTPUT_DIR` (default `outputs`). Its report
filename includes the run ID, agent name, and sanitized target/disease labels.
In the terminal it shows a short running message and a completion status with the
report path; detailed warnings and report data remain in the saved JSON. Use
`--print` only when you want the full JSON echoed to the terminal.

## Run both agents

Run the agents one after the other from the repository root. Each loads its own
environment file and writes a separate report:

```powershell
python -m agents.literature_agent.run_live "EGFR" "non-small cell lung cancer"
python -m agents.target_agent --target "EGFR" --gene EGFR --disease "non-small cell lung cancer"
```

Automatically generated report names resemble:

```text
outputs\run_2026_10_04_001_literature_agent_egfr_non_small_cell_lung_cancer.json
outputs\run_2026_10_04_001_target_agent_egfr_non_small_cell_lung_cancer.json
```

Each agent maintains its run counter independently. The Literature Agent can also
be used as a LangGraph node via `build_literature_graph`; the Target Agent exposes
`target_agent_node` from `agents.target_agent.langgraph_node`.

## Run agents with JSON input

The root `main.py` accepts a JSON request file (or `-` to read JSON from standard
input). Choose `"target"`, `"literature"`, or `"both"` in the `agent` field.

Target Agent request:

```json
{
  "agent": "target",
  "target": "EGFR",
  "gene": "EGFR",
  "disease": "non-small cell lung cancer",
  "options": {
    "run_id": "egfr-lung-01",
    "output_dir": "outputs",
    "no_cache": false
  }
}
```

Literature Agent request:

```json
{
  "agent": "literature",
  "target": "EGFR",
  "disease": "non-small cell lung cancer",
  "objective": "inhibitors",
  "options": {
    "sources": ["chembl", "pubmed", "europepmc"],
    "max_papers": 8,
    "fast": true
  }
}
```

Run a request file or pipe a request to stdin:

```powershell
python main.py request.json
Get-Content request.json | python main.py -
```

Use `"agent": "both"` to run both against the same target and disease. The JSON
result is printed to stdout; unless `options.output_file` is provided, each
agent also saves its usual report under `outputs/` (or `options.output_dir`).
With `output_file`, the JSON result is saved at that path instead. The
`output_file` option must name a file; `output_dir` must name a directory.
Set `"fast": true` to limit literature searching to one query and at most three
papers, reduce Target Agent source limits, and use shorter network timeouts with
fewer retries. This can produce less complete reports; omit it for the full
search. Existing agent-specific CLI commands continue to work unchanged.

## Tests

The test suites use fake API/LLM responses and can be run offline:

```powershell
python -m unittest discover -s tests
python -m pytest agents\literature_agent\tests
python -m unittest discover -s agents\target_agent\tests
```
