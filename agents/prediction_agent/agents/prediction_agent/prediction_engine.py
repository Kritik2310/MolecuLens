"""Prediction execution for bioactivity and optional toxicity/ADMET models.

The repository currently contains a target-specific Random Forest bioactivity
model only. Toxicity and ADMET adapters are supported as extension points, but
are reported as unavailable until real endpoint-specific models are supplied.
"""

from __future__ import annotations

from pathlib import Path
from rdkit import DataStructs
from typing import Any

import pandas as pd

from .config import TARGET_CONFIG
from .featurizer import mol_from_smiles, morgan_fingerprint
from .predictor import TargetPredictor


class ReliabilityAssessor:
    """Report model/data limitations without inventing a confidence score."""

    def __init__(self, training_dir: str | Path):
        self.training_dir = Path(training_dir)
        self._training_fingerprints: dict[str, tuple[list[Any], int, int]] = {}

    def _get_training_fingerprints(self, target: str) -> tuple[list[Any], int, int]:
        if target in self._training_fingerprints:
            return self._training_fingerprints[target]

        training_path = self.training_dir / f"{target.lower()}_demo_training.csv"
        if not training_path.exists():
            result = ([], 0, 0)
            self._training_fingerprints[target] = result
            return result

        frame = pd.read_csv(training_path)
        target_rows = frame[
            frame["target"].astype(str).str.upper() == target.upper()
        ] if "target" in frame.columns else frame.iloc[0:0]
        fingerprints = []
        valid_count = 0
        if "smiles" in target_rows.columns:
            for training_smiles in target_rows["smiles"].dropna().astype(str):
                try:
                    fingerprints.append(morgan_fingerprint(mol_from_smiles(training_smiles)))
                    valid_count += 1
                except ValueError:
                    continue
        result = (fingerprints, int(len(target_rows)), valid_count)
        self._training_fingerprints[target] = result
        return result

    def assess(self, target: str, smiles: str, predictor: TargetPredictor) -> dict[str, Any]:
        training_path = self.training_dir / f"{target.lower()}_demo_training.csv"
        warnings: list[str] = []
        max_similarity = None
        training_rows = None
        valid_training_smiles = 0

        if training_path.exists():
            fingerprints, training_rows, valid_training_smiles = self._get_training_fingerprints(target)
            if fingerprints:
                query_fingerprint = morgan_fingerprint(mol_from_smiles(smiles))
                similarities = [
                    float(DataStructs.TanimotoSimilarity(query_fingerprint, training_fp))
                    for training_fp in fingerprints
                ]
                max_similarity = round(max(similarities), 4)

        training_note = TARGET_CONFIG[target].get(
            "training_data_note",
            "Training-data provenance has not been certified.",
        )
        is_synthetic = bool(TARGET_CONFIG[target].get("training_data_is_synthetic", False))

        if is_synthetic:
            warnings.append(
                "The repository training labels are synthetic demonstration labels; "
                "model metrics and predictions are not scientifically valid evidence."
            )
        warnings.append(
            "No calibrated probability or validated applicability-domain threshold "
            "is configured; the nearest-training similarity is descriptive only."
        )

        if max_similarity is None:
            warnings.append("Nearest-dataset-compound similarity could not be calculated.")

        return {
            "assessment_status": "descriptive_only",
            "prediction_probability_calibrated": False,
            "nearest_dataset_compound_similarity": max_similarity,
            "similarity_method": "Morgan fingerprint Tanimoto similarity",
            "applicability_domain": {
                "status": "not_calibrated",
                "threshold": None,
                "interpretation": (
                    "A similarity value is provided for context only; no validated "
                    "inside/outside applicability-domain threshold is available."
                ),
            },
            "model_validation_metrics": predictor.metrics,
            "validation_protocol": (
                "Single stratified holdout: 75% training / 25% test, random_state=42; "
                "metrics are unstable with the small synthetic demo dataset."
            ),
            "training_data": {
                "file": training_path.name,
                "rows_for_target": training_rows,
                "valid_dataset_smiles_compared": valid_training_smiles,
                "is_synthetic_demo_data": is_synthetic,
                "note": training_note,
            },
            "warnings": warnings,
        }


class PredictionEngine:
    """Run the existing Random Forest bioactivity model and optional model adapters.

    Optional toxicity/admet predictors must expose:
        predict(smiles: str, descriptors: dict) -> dict

    Their returned dictionaries should contain endpoint values, units, model
    identifiers/versions and any uncertainty or applicability information.
    """

    def __init__(
        self,
        training_dir: str | Path,
        endpoint_predictors: dict[str, Any] | None = None,
    ):
        self.training_dir = Path(training_dir)
        self.predictors: dict[str, TargetPredictor] = {}
        self.endpoint_predictors = {
            str(key).lower(): value
            for key, value in (endpoint_predictors or {}).items()
        }
        self.reliability_assessor = ReliabilityAssessor(self.training_dir)

    def prepare_target(self, target: str) -> TargetPredictor:
        """Load and train the target model once, preserving original failure behavior."""
        if target not in self.predictors:
            csv_path = self.training_dir / f"{target.lower()}_demo_training.csv"
            if not csv_path.exists():
                raise FileNotFoundError(f"Training file not found: {csv_path}")
            self.predictors[target] = TargetPredictor(
                target, str(csv_path)
            ).train()
        return self.predictors[target]

    def _run_optional_endpoint(
        self,
        endpoint: str,
        smiles: str,
        descriptors: dict[str, Any],
    ) -> dict[str, Any]:
        predictor = self.endpoint_predictors.get(endpoint)
        if predictor is None:
            return {
                "status": "unavailable",
                "value": None,
                "reason": (
                    f"No {endpoint.upper()} prediction model is configured in this repository. "
                    "No value has been inferred or fabricated."
                ),
            }

        try:
            if hasattr(predictor, "predict"):
                result = predictor.predict(smiles, descriptors)
            elif callable(predictor):
                result = predictor(smiles, descriptors)
            else:
                raise TypeError(
                    f"The configured {endpoint} predictor must be callable or expose predict()."
                )

            if not isinstance(result, dict):
                raise TypeError("Endpoint predictor must return a dictionary.")

            endpoint_data = dict(result)
            endpoint_data.pop("status", None)
            return {"status": "completed", **endpoint_data}
        except Exception as exc:  # isolate optional endpoint failures
            return {
                "status": "failed",
                "value": None,
                "reason": f"{type(exc).__name__}: {exc}",
            }

    def predict_candidate(self, target: str, candidate: dict[str, Any]) -> dict[str, Any]:
        predictor = self.prepare_target(target)
        smiles = candidate["smiles"]

        # Preserve the original Random Forest output: label + class-1 probability.
        bioactivity = predictor.predict(smiles)
        reliability = self.reliability_assessor.assess(target, smiles, predictor)

        toxicity = self._run_optional_endpoint(
            "toxicity", smiles, candidate["descriptors"]
        )
        admet = self._run_optional_endpoint(
            "admet", smiles, candidate["descriptors"]
        )

        return {
            "prediction": bioactivity,
            "endpoint_predictions": {
                "bioactivity": {
                    "status": "completed",
                    "endpoint": "binary compound-target activity classification",
                    "value": bioactivity["score"],
                    "value_type": "class_1_probability",
                    "label": bioactivity["label"],
                    "unit": None,
                    "model": TARGET_CONFIG[target]["model_name"],
                },
                "toxicity": toxicity,
                "admet": admet,
            },
            "reliability": reliability,
        }
