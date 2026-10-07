import json
from datetime import datetime, timezone
from pathlib import Path

from .config import TARGET_CONFIG, SUPPORTED_TARGETS
from .featurizer import canonical_smiles, descriptors_as_dict
from .predictor import TargetPredictor

class PredictionAgent:
    """
    Unified Prediction Agent.

    Input:
        MoleculeAgent-style JSON containing:
          disease
          target
          candidate_molecules[]

    Supported demo targets:
        BACE1 -> Alzheimer's Disease
        DPP4  -> Type 2 Diabetes

    The same interface is used irrespective of disease/target.
    """

    def __init__(self, training_dir: str):
        self.training_dir = Path(training_dir)
        self.predictors = {}

    def _get_target(self, input_data):
        target = input_data.get("target", {})
        gene_symbol = target.get("gene_symbol")
        target_name = target.get("name")

        value = gene_symbol or target_name
        if not value:
            raise ValueError("Input must contain target.name or target.gene_symbol.")

        value_upper = str(value).upper()
        if value_upper not in SUPPORTED_TARGETS:
            raise ValueError(
                f"Unsupported target '{value}'. Supported targets: {sorted(SUPPORTED_TARGETS)}"
            )
        return value_upper

    def _get_predictor(self, target):
        if target not in self.predictors:
            csv_path = self.training_dir / f"{target.lower()}_demo_training.csv"
            if not csv_path.exists():
                raise FileNotFoundError(f"Training file not found: {csv_path}")
            self.predictors[target] = TargetPredictor(target, str(csv_path)).train()
        return self.predictors[target]

    def run(self, input_data):
        if not isinstance(input_data, dict):
            raise ValueError("Prediction Agent input must be a JSON object.")

        target = self._get_target(input_data)
        disease = input_data.get("disease", {}).get("name", TARGET_CONFIG[target]["disease"])
        candidates = input_data.get("candidate_molecules", [])

        if not isinstance(candidates, list) or not candidates:
            raise ValueError("candidate_molecules must be a non-empty list.")

        predictor = self._get_predictor(target)
        predictions = []
        rejected = []

        for idx, candidate in enumerate(candidates, start=1):
            smiles = candidate.get("smiles")
            if not smiles:
                rejected.append({
                    "input_index": idx,
                    "name": candidate.get("name"),
                    "reason": "Missing SMILES"
                })
                continue

            try:
                canonical = canonical_smiles(smiles)
                result = predictor.predict(canonical)
                predictions.append({
                    "rank": 0,
                    "name": candidate.get("name"),
                    "chembl_id": candidate.get("chembl_id"),
                    "pubchem_cid": candidate.get("pubchem_cid"),
                    "smiles": canonical,
                    "descriptors": descriptors_as_dict(canonical),
                    "prediction": result,
                    "source": candidate.get("source")
                })
            except ValueError as exc:
                rejected.append({
                    "input_index": idx,
                    "name": candidate.get("name"),
                    "reason": str(exc)
                })

        predictions.sort(key=lambda x: x["prediction"]["score"], reverse=True)
        for rank, item in enumerate(predictions, start=1):
            item["rank"] = rank

        return {
            "agent": "PredictionAgent",
            "run_id": input_data.get(
                "run_id",
                datetime.now(timezone.utc).strftime("run_%Y%m%d_%H%M%S")
            ),
            "status": "success" if predictions else "failed",
            "input_summary": {
                "disease": disease,
                "target": {
                    "name": input_data.get("target", {}).get("name"),
                    "gene_symbol": input_data.get("target", {}).get("gene_symbol"),
                    "uniprot_id": input_data.get("target", {}).get("uniprot_id")
                },
                "candidate_count": len(candidates),
                "valid_candidate_count": len(predictions),
                "rejected_candidate_count": len(rejected)
            },
            "model": {
                "name": TARGET_CONFIG[target]["model_name"],
                "version": TARGET_CONFIG[target]["model_version"],
                "task": "binary compound-target activity classification",
                "features": [
                    "Morgan fingerprint (radius=2, 2048 bits)",
                    "Molecular Weight",
                    "LogP",
                    "TPSA",
                    "HBD",
                    "HBA",
                    "Rotatable Bonds"
                ],
                "training_metrics": predictor.metrics,
                "training_data_note": "DEMO/TOY labels in this repository; replace with processed ChEMBL activity data for real evaluation."
            },
            "predictions": predictions,
            "rejected_candidates": rejected,
            "summary": (
                f"Computational candidate prioritization completed for "
                f"{disease} -> {input_data.get('target', {}).get('name', target)}."
            ),
            "limitations": [
                "These predictions are computational prioritization results, not proof of drug efficacy.",
                "The included training labels are synthetic demonstration labels and must not be used for scientific conclusions.",
                "Experimental validation is required.",
                "For the research version, train on consistently processed target-specific ChEMBL activity data."
            ],
            "provenance": {
                "candidate_source": input_data.get("provenance", {}).get("source"),
                "prediction_generated_at": datetime.now(timezone.utc).isoformat()
            }
        }

def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)

def save_json(data, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--training-dir", default="data/sample")
    args = parser.parse_args()

    agent = PredictionAgent(args.training_dir)
    result = agent.run(load_json(args.input))
    save_json(result, args.output)
    print(f"Prediction output written to {args.output}")
