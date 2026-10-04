# MolecuLens

## Project structure

```text
MolecuLens/
|-- agents/
|   |-- literature_agent/
|   |   |-- literature_agent.py
|   |   |-- tools.py
|   |   |-- run_live.py
|   |   |-- requirements.txt
|   |   `-- tests/
|   |       `-- test_literature_agent.py
|   `-- target_agent/
|       |-- __main__.py
|       |-- pipeline.py
|       |-- sources/
|       |-- tests/
|       `-- requirements.txt
|-- main.py
|-- requirements.txt
`-- README.md
```

## Run

For complete agent setup instructions, directory details, CLI options, and examples,
see [AGENTS.md](./AGENTS.md).

From the repository root, install both agents' dependencies and create a separate
environment file for each agent:

```powershell
python -m pip install -r agents/literature_agent/requirements.txt
python -m pip install -r agents/target_agent/requirements.txt
Copy-Item agents/literature_agent/.env.example agents/literature_agent/.env
Copy-Item agents/target_agent/.env.example agents/target_agent/.env
```

Put the literature agent's API key and NCBI settings in
`agents/literature_agent/.env`; put the target agent's API key in
`agents/target_agent/.env`. Each agent reads only its own `.env`, so you can use
different API keys. Run both commands from the repository root; both write reports
under `outputs/`:

```powershell
python -m agents.literature_agent.run_live "EGFR" "non-small cell lung cancer"
python -m agents.target_agent --target "EGFR" --gene EGFR --disease "non-small cell lung cancer" --out outputs
```

Both reports are saved in `outputs/` with a dated run number, agent name, and sanitized
target/disease label. For example:

```text
run_2026_10_04_001_literature_agent_egfr_non_small_cell_lung_cancer.json
run_2026_10_04_001_target_agent_egfr_non_small_cell_lung_cancer.json
```

The literature agent also accepts `--out <file>` if you want to choose a different report path.

The target agent can also be integrated as a LangGraph node with
`from agents.target_agent.langgraph_node import target_agent_node`. Its cache is kept under
`agents/target_agent/`.

## Tests

```powershell
python -m pytest agents/literature_agent/tests
python -m unittest discover -s agents/target_agent/tests
```
