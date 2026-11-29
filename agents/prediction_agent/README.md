# MolecuLens Prediction Agent

The Prediction Agent keeps the original target-specific Random Forest bioactivity
workflow and organizes it into three main modules:

```text
Molecule Agent JSON
        |
        v
preprocessing.py
  - Validate input, target and SMILES
  - Canonicalize SMILES and remove duplicate structures
  - Calculate the original six RDKit descriptors
  - Generate Morgan fingerprints (radius 2, 2048 bits)
        |
        v
prediction_engine.py
  - Existing target-specific Random Forest bioactivity prediction
  - Reliability context (training-data provenance and nearest-training similarity)
  - Optional toxicity and ADMET model adapters
        |
        v
postprocessing.py
  - Candidate comparison using the existing bioactivity score
  - Backwards-compatible JSON output formatting
  - Prediction feedback evaluation
        |
        v
Prediction JSON
```

## Supported demo targets

- Alzheimer's Disease -> BACE1
- Type 2 Diabetes -> DPP4

The public entry-point interface remains:

```python
from agents.prediction_agent.agent import PredictionAgent

agent = PredictionAgent(training_dir="../../data/sample")
result = agent.run(molecule_agent_output)
```

The legacy output keys `status`, `predictions`, `rejected_candidates`,
`input_summary`, `model`, `summary`, `limitations` and `provenance` are retained
for the existing integrated pipeline. New fields include `endpoint_predictions`,
`reliability`, `candidate_comparison`, `feedback_evaluation` and `capabilities`.

## Run the existing BACE1 Molecule Agent output

From the `agents/prediction_agent` directory:

```bash
pip install -r ../../requirements.txt

python -m agents.prediction_agent.agent \
  --input ../molecule_agent/outputs/bace1_molecule_output.json \
  --output outputs/bace1_prediction_output.json \
  --training-dir ../../data/sample
```

The DPP4 model can be used with a Molecule Agent JSON whose target gene symbol
is `DPP4` and which contains a non-empty `candidate_molecules` list. The ZIP does
not currently include a DPP4 Molecule Agent output JSON.

## Bioactivity score meaning

The existing classifier returns:

- `label`: `active` or `inactive` at the existing 0.5 class-probability cutoff.
- `score`: the Random Forest class-1 probability.

This score is **not** pIC50, binding affinity, experimental activity, or a
calibrated confidence estimate. Candidate ranking currently uses this score
alone to preserve the original behavior; it does not combine incomparable
bioactivity, toxicity and ADMET scales into an unsupported composite score.

## Toxicity and ADMET availability

No toxicity or ADMET model artifacts or training datasets are present in this
repository. The new prediction engine therefore emits explicit `unavailable`
endpoint results with null values instead of fabricating estimates.

To provide a real endpoint model, pass an adapter to `PredictionAgent`:

```python
class MyToxicityPredictor:
    def predict(self, smiles: str, descriptors: dict) -> dict:
        # Run a validated, endpoint-specific model here.
        return {
            "endpoint": "your_toxicity_endpoint",
            "value": 0.0,
            "unit": "your_unit",
            "model_id": "toxicity-model-version",
        }

agent = PredictionAgent(
    training_dir="../../data/sample",
    endpoint_predictors={"toxicity": MyToxicityPredictor()},
)
```

An ADMET adapter can be supplied using the `admet` key. Its result should
identify the individual ADMET endpoints, units, model version and uncertainty
information. Models should be validated for their intended endpoint and
applicability domain before use.

## Reliability assessment

The current reliability section is intentionally descriptive. It reports
existing holdout metrics, data provenance and nearest-training-compound Morgan
Tanimoto similarity. It does not assign an arbitrary confidence percentage or
claim an inside/outside applicability-domain decision because no calibrated
probability or validated similarity threshold is configured.

## Important scientific limitation

The included BACE1 and DPP4 CSVs contain **synthetic demonstration labels**.
They are not experimental target-specific activity data. Metrics and outputs
from these files are useful for demonstrating the software pipeline only and
must not support scientific or therapeutic conclusions.

For research use, replace them with consistently curated experimental activity
data, document assay units and activity thresholds, use target-appropriate
train/test separation, and perform external validation. Experimental validation
is required for any candidate-level biological claim.
