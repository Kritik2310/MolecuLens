"""MolecuLens Prediction Agent entry point.

Preserves the original PredictionAgent(training_dir).run(input_data) interface
and legacy output keys while delegating work to three focused modules:
preprocessing.py, prediction_engine.py and postprocessing.py.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .prediction_engine import PredictionEngine
from .preprocessing import MoleculePreprocessor
from .postprocessing import PredictionOutputFormatter


class PredictionAgent:
    """Unified, backwards-compatible MolecuLens Prediction Agent."""

    def __init__(
        self,
        training_dir: str,
        endpoint_predictors: dict[str, Any] | None = None,
    ):
        self.training_dir = Path(training_dir)
        self.preprocessor = MoleculePreprocessor()
        self.prediction_engine = PredictionEngine(
            training_dir=self.training_dir,
            endpoint_predictors=endpoint_predictors,
        )
        # Keep the old cache attribute available for integrations that inspected it.
        self.predictors = self.prediction_engine.predictors

    def run(self, input_data: dict[str, Any]) -> dict[str, Any]:
        prepared = self.preprocessor.prepare(input_data)
        predictions: list[dict[str, Any]] = []
        rejected = list(prepared["rejected_candidates"])
        model_metrics: dict[str, Any] | None = None

        # Train/load the target-specific bioactivity model once before candidate-level
        # handling. Missing or malformed training data remain explicit fatal errors,
        # matching the original PredictionAgent behavior.
        if prepared["prepared_candidates"]:
            target_predictor = self.prediction_engine.prepare_target(prepared["target"])
            model_metrics = target_predictor.metrics

        for candidate in prepared["prepared_candidates"]:
            try:
                result = self.prediction_engine.predict_candidate(
                    prepared["target"], candidate
                )
                predictions.append({
                    "rank": 0,
                    "candidate_id": candidate["candidate_id"],
                    "name": candidate.get("name"),
                    "chembl_id": candidate.get("chembl_id"),
                    "pubchem_cid": candidate.get("pubchem_cid"),
                    "smiles": candidate["smiles"],
                    "descriptors": candidate["descriptors"],
                    "fingerprint": candidate["fingerprint"],
                    "prediction": result["prediction"],
                    "endpoint_predictions": result["endpoint_predictions"],
                    "reliability": result["reliability"],
                    "source": candidate.get("source"),
                })
            except (ValueError, TypeError, KeyError) as exc:
                rejected.append({
                    "input_index": candidate["input_index"],
                    "candidate_id": candidate["candidate_id"],
                    "name": candidate.get("name"),
                    "reason": f"Prediction failed: {type(exc).__name__}: {exc}",
                })

        return PredictionOutputFormatter.format_output(
            input_data=input_data,
            prepared=prepared,
            predictions=predictions,
            rejected_candidates=rejected,
            model_metrics=model_metrics,
        )


def load_json(path: str | Path) -> dict[str, Any]:
    with open(path, "r", encoding="utf-8") as file:
        return json.load(file)


def save_json(data: dict[str, Any], path: str | Path) -> None:
    output_path = Path(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as file:
        json.dump(data, file, indent=2, ensure_ascii=False)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Run the MolecuLens Prediction Agent.")
    parser.add_argument("--input", required=True, help="Molecule Agent JSON input")
    parser.add_argument("--output", required=True, help="Path for prediction JSON output")
    parser.add_argument("--training-dir", default="data/sample", help="Directory containing target training CSVs")
    args = parser.parse_args()

    agent = PredictionAgent(args.training_dir)
    result = agent.run(load_json(args.input))
    save_json(result, args.output)
    print(f"Prediction output written to {args.output}")
