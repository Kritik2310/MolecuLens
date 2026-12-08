# MolecuLens: Integrated Agents

This branch connects the four research agents in one run:

**Literature → Target → Molecule + Feedback → Prediction**

**Start here:** From the repository root on `integrated-agents`, run `python main.py --target BACE1`. The terminal shows which stage is running and prints the path to the saved report when the run finishes.

[Quick start](#quick-start) · [How the agents connect](#how-the-agents-connect) · [Reading the statuses](#reading-the-statuses) · [Output files](#output-files) · [Tests and Git workflow](#tests-and-git-workflow)

## Quick start

### 1. Get the branch

For a new checkout:

```powershell
git clone --branch integrated-agents https://github.com/Kritik2310/MolecuLens.git
cd MolecuLens
```

If you already have the repo, use the same folder. Run `git status` first so you know whether you have local edits:

```powershell
git fetch origin
git switch integrated-agents
git pull --ff-only origin integrated-agents
```

### 2. Install the packages

Use a Python virtual environment. Python 3.11 or 3.12 is a good starting point. In the VS Code PowerShell terminal:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt -r agents/literature_agent/requirements.txt -r agents/target_agent/requirements.txt
```

On macOS/Linux, use `python3 -m venv .venv` and `source .venv/bin/activate`, then run the same install command. If PowerShell blocks activation, use `.\.venv\Scripts\python.exe` in place of `python` for the remaining commands.

### 3. Configure Groq for live evidence

Set `GROQ_API_KEY` in your local environment, or put it in both of these local files:

- `agents/literature_agent/.env`
- `agents/target_agent/.env`

Use a line like `GROQ_API_KEY=your_key_here`, replacing the placeholder in your own editor. Never commit or share the real key. Without it, Literature cannot extract claims and Target skips its LLM-based synthesis. A missing key does not automatically stop the rest of the pipeline.

### 4. Run a target

```powershell
python main.py --target BACE1
python main.py --target DPP4
python main.py --target EGFR
python main.py --target BACE1 --disease "Alzheimer's disease"
```

- The value after `--target` goes straight to Literature. Use the target name or gene symbol. Put multi-word names in quotes.
- `--disease` is optional. Without it, the search is target-only; the pipeline does not pick a disease for you.
- **Prediction has demo models for BACE1 and DPP4 only.** Other targets can run through the earlier stages when the sources resolve them. If an unsupported target reaches Prediction, that stage is skipped.
- The short command uses fast mode. For an existing request file, use `python main.py examples/requests/integrated.json`. See the [request examples](examples/requests/) for options such as source selection or output directories.
- Integrated runs show progress and the result path, not the full JSON. Add `--json` if you need the complete result printed to stdout.

## How the agents connect

| Stage | What it does | What the next stage receives |
| --- | --- | --- |
| **1. Literature** | Looks up papers for the target, with a disease filter if supplied. Extracts claims and checks them against their source text. | Target can reuse supported claims with a matching paper and quote. |
| **2. Target** | Resolves the target and gathers biological context. It can still profile the target if Literature is unavailable. | Target name, gene symbol, UniProt ID, target type, and disease context if supplied. |
| **3. Molecule + Feedback** | Retrieves candidate compounds from ChEMBL, enriches them with PubChem, and calls the existing feedback evaluator. The evaluator can ask Molecule to retry. | Only candidates from an accepted batch go to Prediction. Warnings are saved with the run. |
| **4. Prediction** | Ranks accepted candidates for a supported target with the existing demo model. | The run report records candidate rankings, model details, and limitations. |

The prediction training labels are synthetic demo data. Treat the rankings as a software demonstration, not experimental evidence of activity, safety, or efficacy. This branch covers the four-agent workflow; the UI and Report Agent are separate work.

## Reading the statuses

| Terminal status | What it means | Where to look |
| --- | --- | --- |
| **RUNNING** | The stage has started. A network-backed stage can take time to respond. | Wait for its next status line. |
| **SUCCESS** | The stage produced a result and met its completion criteria. A successful Literature stage can still have zero verified claims, and Prediction can still list rejected candidates. | Open the stage JSON if you need details. |
| **PARTIAL** | The stage produced a usable result but missed some evidence or work. For example, Target can resolve a UniProt ID without disease-specific evidence when you omit `--disease`. | Check `target_agent.json` → `warnings` or `literature_agent.json` → `errors`. |
| **FAILED** | The stage could not complete. A Literature failure can still leave enough information for Target to continue. A failed Target, rejected Molecule batch, or failed Prediction makes the overall run fail. | Read that stage's `reason`, `errors`, or `warnings`. The combined report identifies the blocking stage with `failed_stage` when applicable. |
| **SKIPPED** | The stage did not run, for example because a required stage failed, no candidates were available, or the target has no prediction model. | Read the stage's `reason`. |

**Molecule evaluation has its own verdict:** `PASS` proceeds; `WARNING` proceeds and keeps the issues in the report; `FAIL` can trigger a bounded retry and blocks Prediction if the batch is still rejected. Look in `molecule_evaluation.json` for the verdict and attempt count.

**Overall result:** `success` means all four stages reported success. `partial` means a stage was incomplete or skipped without a blocking failure, for example if Literature failed but the later stages completed. `failed` means a required handoff or Prediction failed. The CLI exit code is `0` for success or partial, `1` for a failed integrated run, and `2` for invalid input. Check the saved status rather than relying on the exit code alone.

## Output files

Open the absolute path printed after **Result:** in the VS Code terminal. Each run gets its own timestamped folder:

```text
outputs/integrated/<run-folder>/
  integrated_pipeline.json   Combined result, statuses, and counts
  literature_agent.json      Papers, claims, and source errors
  target_agent.json          Resolved target, evidence, and warnings
  molecule_agent.json        Candidate batch or failure details
  molecule_evaluation.json   Verdict and attempt count, when evaluated
  prediction_agent.json      Rankings, or why Prediction was skipped
```

Start with `integrated_pipeline.json`, then open the individual stage file for any warning or failure. The output stays on your machine unless you share it.

## Tests and Git workflow

```powershell
python -m pytest -q
```

These tests use fixtures rather than requiring live API keys. Passing them verifies the code paths, not live provider availability. For a live check, try BACE1 or DPP4 and inspect all four stage statuses in the saved result.

- Keep integration changes on `integrated-agents`. Do not commit or push to `main`.
- Stage only the files you intend to share. Check `git diff --cached --name-only` before committing.
- Keep `.env`, virtual environments, caches, and generated outputs out of commits. Some old output JSON is already tracked, so `.gitignore` alone will not keep new edits to those files out of a commit.

For more detail: [CLI runner](main.py) · [Literature code](agents/literature_agent/) · [Target Agent](agents/target_agent/README.md) · [Molecule Agent](agents/molecule_agent/README.md) · [Prediction Agent](agents/prediction_agent/README.md).
