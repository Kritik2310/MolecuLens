"""Candidate comparison, output formatting and prediction feedback evaluation."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from .config import TARGET_CONFIG


class CandidateComparator:
    """Rank candidates using the existing bioactivity classifier score."""

    @staticmethod
    def compare(predictions: list[dict[str, Any]]) -> dict[str, Any]:
        ordered = sorted(
            predictions,
            key=lambda item: item["prediction"]["score"],
            reverse=True,
        )
        # Preserve the original API behavior: the main predictions list is ranked too.
        predictions[:] = ordered

        for rank, item in enumerate(ordered, start=1):
            item["rank"] = rank

        return {
            "ranking_method": "descending Random Forest class-1 probability",
            "ranking_basis": (
                "The existing binary classifier's predicted probability for the active class. "
                "This is not pIC50, binding affinity, or a calibrated probability."
            ),
            "candidate_count": len(ordered),
            "ranked_candidates": [
                {
                    "rank": item["rank"],
                    "candidate_id": item["candidate_id"],
                    "name": item.get("name"),
                    "chembl_id": item.get("chembl_id"),
                    "bioactivity_label": item["prediction"]["label"],
                    "bioactivity_score": item["prediction"]["score"],
                    "descriptors": item.get("descriptors", {}),
                    "nearest_dataset_compound_similarity": item.get(
                        "reliability", {}
                    ).get("nearest_dataset_compound_similarity"),
                }
                for item in ordered
            ],
            "interpretation": (
                "Ranking reflects only the available demo bioactivity model. Toxicity and ADMET "
                "were not included because endpoint-specific models are not present."
            ),
        }


class PredictionFeedbackEvaluator:
    """Check prediction-run completeness and report actionable limitations."""

    def evaluate(
        self,
        prepared_candidates: list[dict[str, Any]],
        predictions: list[dict[str, Any]],
        rejected_candidates: list[dict[str, Any]],
    ) -> dict[str, Any]:
        issues: list[str] = []
        recommendations: list[str] = []

        predicted_ids = {str(item.get("candidate_id")) for item in predictions}
        prepared_ids = {str(item.get("candidate_id")) for item in prepared_candidates}
        all_prepared_predicted = bool(prepared_candidates) and prepared_ids.issubset(predicted_ids)
        model_metadata_present = all(
            item.get("endpoint_predictions", {})
            .get("bioactivity", {})
            .get("model")
            for item in predictions
        ) if predictions else False

        if not all_prepared_predicted:
            issues.append("One or more preprocessed candidates did not receive a bioactivity result.")
            recommendations.append("Review candidate-level prediction errors and retry eligible candidates.")

        if not predictions:
            issues.append("No candidates received a bioactivity prediction.")

        if not model_metadata_present:
            issues.append("Bioactivity model metadata is missing for one or more predictions.")

        endpoint_statuses: dict[str, list[str]] = {
            endpoint: [
                item.get("endpoint_predictions", {}).get(endpoint, {}).get("status", "missing")
                for item in predictions
            ]
            for endpoint in ("toxicity", "admet")
        }

        for endpoint, statuses in endpoint_statuses.items():
            if not predictions or any(status != "completed" for status in statuses):
                if "unavailable" in statuses or not predictions:
                    issues.append(
                        f"{endpoint.upper()} predictions are unavailable because no "
                        f"{endpoint.upper()} model is configured."
                    )
                elif "failed" in statuses:
                    issues.append(
                        f"One or more {endpoint.upper()} model executions failed."
                    )
                else:
                    issues.append(
                        f"One or more {endpoint.upper()} results are missing."
                    )
                if endpoint == "toxicity":
                    recommendations.append(
                        "Integrate and validate a toxicity model before interpreting toxicity."
                    )
                else:
                    recommendations.append(
                        "Integrate endpoint-specific ADMET models and document their training data."
                    )

        if rejected_candidates:
            recommendations.append("Review rejected candidates and correct missing, invalid or duplicate structures upstream.")

        if predictions:
            issues.append(
                "The configured bioactivity model uses synthetic demonstration labels and is not suitable for scientific conclusions."
            )
            recommendations.append(
                "Replace demo labels with curated target-specific experimental activity data and re-evaluate the model."
            )

        critical_failure = not predictions or not all_prepared_predicted
        status = "needs_attention" if critical_failure else "passed_with_warnings"

        return {
            "evaluator": "prediction_feedback_evaluator",
            "status": status,
            "checks": {
                "all_preprocessed_candidates_predicted": all_prepared_predicted,
                "bioactivity_model_metadata_present": model_metadata_present,
                "toxicity_endpoint_available": bool(predictions) and all(
                    status == "completed" for status in endpoint_statuses["toxicity"]
                ),
                "admet_endpoint_available": bool(predictions) and all(
                    status == "completed" for status in endpoint_statuses["admet"]
                ),
                "rejected_candidates_present": bool(rejected_candidates),
            },
            "counts": {
                "preprocessed_candidates": len(prepared_candidates),
                "predicted_candidates": len(predictions),
                "rejected_candidates": len(rejected_candidates),
            },
            "issues": issues,
            "recommendations": list(dict.fromkeys(recommendations)),
            "scientific_validation_note": (
                "A successful execution check confirms pipeline completeness only; it does not "
                "validate biological activity, toxicity, ADMET properties or clinical efficacy."
            ),
        }


class PredictionOutputFormatter:
    """Build a backwards-compatible, JSON-serializable Prediction Agent result."""

    @staticmethod
    def _endpoint_capability(predictions: list[dict[str, Any]], endpoint: str) -> str:
        statuses = [
            item.get("endpoint_predictions", {}).get(endpoint, {}).get("status", "missing")
            for item in predictions
        ]
        if statuses and all(status == "completed" for status in statuses):
            return "available"
        if "completed" in statuses:
            return "partially_available"
        if "failed" in statuses:
            return "configured_but_failed"
        return "unavailable_without_configured_model"

    @staticmethod
    def format_output(
        *,
        input_data: dict[str, Any],
        prepared: dict[str, Any],
        predictions: list[dict[str, Any]],
        rejected_candidates: list[dict[str, Any]],
        model_metrics: dict[str, Any] | None,
    ) -> dict[str, Any]:
        target = prepared["target"]
        disease = prepared["disease"]
        ordered = CandidateComparator.compare(predictions)

        # Retain the legacy prediction list and rejected_candidates key consumed by
        # integrated_pipeline.py and existing downstream consumers.
        feedback = PredictionFeedbackEvaluator().evaluate(
            prepared["prepared_candidates"], predictions,
            rejected_candidates,
        )

        # The legacy summary and model fields remain available.
        model_config = TARGET_CONFIG[target]
        return {
            "agent": "PredictionAgent",
            "run_id": prepared.get("run_id") or input_data.get("run_id") or datetime.now(
                timezone.utc
            ).strftime("run_%Y%m%d_%H%M%S"),
            "status": "success" if predictions else "failed",
            "input_summary": {
                "disease": disease,
                "target": {
                    "name": prepared.get("target_data", {}).get("name"),
                    "gene_symbol": prepared.get("target_data", {}).get("gene_symbol"),
                    "uniprot_id": prepared.get("target_data", {}).get("uniprot_id"),
                },
                "candidate_count": prepared["input_candidate_count"],
                "valid_candidate_count": len(predictions),
                "rejected_candidate_count": len(rejected_candidates),
            },
            "model": {
                "name": model_config["model_name"],
                "version": model_config["model_version"],
                "task": "binary compound-target activity classification",
                "features": [
                    "Morgan fingerprint (radius=2, 2048 bits)",
                    "Molecular Weight",
                    "LogP",
                    "TPSA",
                    "HBD",
                    "HBA",
                    "Rotatable Bonds",
                ],
                "training_metrics": model_metrics or {},
                "training_data_note": model_config.get(
                    "training_data_note",
                    "Training-data provenance has not been certified.",
                ),
                "training_data_is_synthetic": bool(
                    model_config.get("training_data_is_synthetic", False)
                ),
            },
            "predictions": predictions,
            "rejected_candidates": rejected_candidates,
            "candidate_comparison": ordered,
            "feedback_evaluation": feedback,
            "capabilities": {
                "bioactivity": "available" if predictions else "not_run",
                "toxicity": PredictionOutputFormatter._endpoint_capability(
                    predictions, "toxicity"
                ),
                "admet": PredictionOutputFormatter._endpoint_capability(
                    predictions, "admet"
                ),
                "reliability_assessment": "descriptive_only",
                "candidate_comparison": "available",
                "feedback_evaluation": "available",
            },
            "summary": (
                f"Computational candidate prioritization completed for {disease} -> "
                f"{prepared.get('target_data', {}).get('name', target)}."
            ),
            "limitations": [
                "These predictions are computational prioritization results, not proof of drug efficacy.",
                model_config.get(
                    "training_data_note",
                    "Training-data provenance has not been certified.",
                ),
                "Experimental validation is required.",
                "For the research version, train on consistently processed target-specific experimental activity data.",
                "Toxicity and ADMET values are not generated unless endpoint-specific models are configured.",
                "The bioactivity classifier's class-1 score is not pIC50, binding affinity or calibrated confidence.",
            ],
            "provenance": {
                "candidate_source": prepared.get("input_provenance", {}).get("source"),
                "prediction_generated_at": datetime.now(timezone.utc).isoformat(),
            },
        }
