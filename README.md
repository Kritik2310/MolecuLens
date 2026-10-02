# MolecuLens

## Project structure

```text
MolecuLens/
|-- agents/
|   `-- literature_agent/
|       |-- literature_agent.py
|       |-- tools.py
|       |-- run_live.py
|       |-- requirements.txt
|       `-- tests/
|           `-- test_literature_agent.py
|-- main.py
|-- requirements.txt
`-- README.md
```

## Run

Install the literature agent dependencies:

```powershell
python -m pip install -r agents/literature_agent/requirements.txt
```

Set `GROQ_API_KEY`, then run the agent from the repository root:

```powershell
python -m agents.literature_agent.run_live "TARGET NAME" "DISEASE NAME"
```

## Tests

```powershell
python -m pytest agents/literature_agent/tests
```
