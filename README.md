# MolecuLens

MolecuLens includes agents for target profiling, literature search, molecule
retrieval, and candidate prioritization. Run commands from the repository root
(the folder containing `agents/`). Setup instructions are provided for Windows,
macOS, and Linux.

## Project structure

```text
MolecuLens/
|-- agents/
|   |-- __init__.py
|   |-- molecule_agent/               # ChEMBL retrieval and feedback
|   |   |-- molecule_agent.py
|   |   |-- feedback_evaluator.py
|   |   |-- integrated_pipeline.py
|   |   |-- requirements.txt
|   |   |-- outputs/bace1_molecule_output.json
|   |   `-- README.md
|   |-- prediction_agent/             # Candidate activity prioritization
|   |   |-- README.md
|   |   |-- requirements.txt
|   |   |-- outputs/
|   |   |   |-- bace1_prediction_cli.json
|   |   |   `-- bace1_prediction_output.json
|   |   `-- agents/
|   |       `-- prediction_agent/
|   |           |-- __init__.py
|   |           |-- agent.py
|   |           |-- config.py
|   |           |-- featurizer.py
|   |           |-- postprocessing.py
|   |           |-- prediction_engine.py
|   |           |-- preprocessing.py
|   |           `-- predictor.py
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
|-- data/sample/                       # Shared Prediction Agent training data
|   |-- bace1_demo_training.csv
|   `-- dpp4_demo_training.csv
|-- data/
|   `-- sample/
|       |-- bace1_demo_training.csv
|       `-- dpp4_demo_training.csv
|-- examples/
|   `-- requests/
|       |-- all_agents.json
|       |-- both.json
|       |-- braf_melanoma.json
|       |-- dpp4_diabetes.json
|       |-- egfr_lung_cancer.json
|       |-- integrated.json
|       |-- literature.json
|       `-- target.json
|-- outputs/                           # Generated reports (git-ignored)
|-- tests/
|   `-- test_json_input.py
|-- main.py
|-- run_molecule.py                    # Molecule Agent CLI
|-- run_pipeline.py                    # Molecule + Prediction CLI
|-- test_input.json                    # Molecule Agent sample input
|-- request.json
|-- requirements.txt
`-- README.md
```

Local `.env` files, virtual environments, and caches are ignored by Git.
Generated output reports are also ignored by default; only the request examples
under `examples/requests/` are tracked as source files.

## Setup

Clone the repository and enter its root folder:

```bash
git clone https://github.com/Kritik2310/MolecuLens.git
cd MolecuLens
```

These commands also work in Windows PowerShell.

Use Python 3.11 or 3.12 for the broadest compatibility with the scientific
Python dependencies.

Create and activate a virtual environment:

```bash
# macOS/Linux
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
```

```powershell
# Windows PowerShell
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
```

Install the shared Molecule/Prediction dependencies and both other agents'
dependencies into that same environment:

```powershell
# Windows PowerShell
python -m pip install -r requirements.txt
python -m pip install -r agents\literature_agent\requirements.txt
python -m pip install -r agents\target_agent\requirements.txt
```

The same install commands work in macOS/Linux shells with forward slashes:

```bash
python -m pip install -r requirements.txt
python -m pip install -r agents/literature_agent/requirements.txt
python -m pip install -r agents/target_agent/requirements.txt
```

Create a local environment file for each agent. In macOS/Linux:

```bash
touch agents/literature_agent/.env agents/target_agent/.env
```

In Windows PowerShell:

```powershell
notepad agents\literature_agent\.env
notepad agents\target_agent\.env
```

Each agent reads its own `.env`, so they can use different API keys. Add your
Groq API key to both local `.env` files for the complete integrated workflow.
The Literature Agent requires a working key; without one, LLM-based literature
extraction cannot run. Optional NCBI contact details can improve responsible
NCBI access. Never put real credentials in `.env.example` or commit local `.env`
files.

For the full integrated workflow, run this from the repository root:

```powershell
python main.py --target BACE1
python main.py --target DPP4
python main.py --target EGFR
python main.py --target EGFR --disease "lung cancer"
```

The `--target` value goes directly to Literature, and `--disease` is an optional
search filter. No disease is assumed when it is omitted. Prediction demo models
are currently available only for BACE1 and DPP4; other targets skip Prediction.
Integrated runs show stage progress and print the absolute path to the saved
result, not the JSON body. Use `--json` if you also want JSON on stdout.

The JSON request form still works:

```bash
python main.py examples/requests/integrated.json
```

On Windows PowerShell, use the same command:

```powershell
python main.py examples/requests/integrated.json
```

The run creates a timestamped directory under `outputs/integrated/` with
separate Literature, Target, Molecule, Molecule Evaluation, Prediction, and combined JSON reports.
The Prediction Agent has demo models only for BACE1 and DPP4; other targets skip
that stage. Its included training CSVs are synthetic demonstration data, not
biological activity measurements.

The agents call external services (including Groq, ChEMBL, PubChem, Europe PMC,
UniProt, KEGG, and Open Targets). A successful setup does not guarantee every
run will complete: network access, service availability/rate limits, valid API
credentials, and currently available LLM models can affect results. Check the
run's status and warnings in its JSON output.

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

## Molecule Agent

The Molecule Agent uses the Target Agent's resolved target to find associated
compounds in ChEMBL, then enriches compound names and PubChem CIDs using
PubChem. It does not rank compounds by potency; candidate prioritization is
handled separately by the Prediction Agent.

The normal way to run it is as part of the integrated workflow:

```bash
python main.py examples/requests/integrated.json
```

In an integrated run, Literature runs first and hands supported, source-linked
claims to Target. After target resolution, Molecule retrieves up to 10 candidate
compounds. The existing feedback evaluator must accept the batch before
Prediction runs for a supported target with candidates. The
Molecule result is saved as `molecule_agent.json` in that run's timestamped
`outputs/integrated/` directory.

To run its standalone demo from the repository root:

```bash
python -m agents.molecule_agent.molecule_agent
```

The standalone script defaults to BACE1; change `selected_target` in
`agents/molecule_agent/molecule_agent.py` to `DPP4` to run the other built-in
example. Molecule resolves its ChEMBL target using the supplied UniProt ID and
requires network access to ChEMBL and PubChem. No API key is required for these
public endpoints. See [the Molecule Agent README](agents/molecule_agent/README.md)
for its input format, output details, and limitations.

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
input). Choose `"target"`, `"literature"`, `"both"`, or `"integrated"` in the
`agent` field.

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
Set `"fast": true` to limit literature searching to one query, reduce Target
Agent source limits, and use shorter network timeouts with fewer retries. Fast
mode defaults to three literature papers, but an explicit `max_papers` value
overrides that limit. For example, `"fast": true` with `"max_papers": 8` requests
up to eight papers. This can produce less complete reports; omit fast mode for
the full search. Existing agent-specific CLI commands continue to work unchanged.

Use `"agent": "integrated"` for Literature → Target → Molecule → Prediction.
The Molecule Agent uses its existing feedback and retry loop before Prediction:

```json
{
  "agent": "integrated",
  "gene": "BACE1",
  "disease": "Alzheimer's Disease",
  "options": {
    "fast": true,
    "max_papers": 3
  }
}
```

Each integrated run saves separate JSON files in a timestamped folder under
`outputs/integrated/` (or under `options.output_dir/integrated/` when configured):
`target_agent.json`, `molecule_agent.json`, `prediction_agent.json`,
`literature_agent.json`, `molecule_evaluation.json` when the Molecule Agent is
reached, and `integrated_pipeline.json`. If `options.output_file`
is provided, an additional copy of the combined result is written to that path.
The included Prediction Agent only supports BACE1 and DPP4 and uses demo training
labels; other targets still receive target, molecule, and literature results,
but prediction is marked as skipped. Treat predictions as demo prioritization
only, not scientific evidence.

Literature starts using the target and disease in the request. Target reuses
supported claims with a known paper and a matching quote; it still resolves the
canonical target itself. If Literature is unavailable or returns no papers,
Target uses its normal profiling flow and the combined run is marked partial if
the downstream stages finish. Target failure stops Molecule and Prediction.

The existing Molecule evaluator controls the next handoff: `PASS` and `WARNING`
allow Prediction; `FAIL` blocks it and preserves the evaluation report. Unsupported
targets or empty accepted batches skip Prediction and make the run partial. Provider
and model limitations remain visible in the relevant stage results.

## Tests

The test suites use fake API/LLM responses and can be run offline:

```powershell
python -m unittest discover -s tests
python -m pytest agents\literature_agent\tests
python -m unittest discover -s agents\target_agent\tests
```
