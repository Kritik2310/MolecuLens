import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path


# --------------------------------------------------
# PATH CONFIGURATION
# --------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BASE_DIR.parent.parent

PREDICTION_PACKAGE_ROOT = (
    PROJECT_ROOT / "agents" / "prediction_agent"
)

TRAINING_DIR = PROJECT_ROOT / "data" / "sample"

sys.path.insert(0, str(PREDICTION_PACKAGE_ROOT))

from agents.molecule_agent.molecule_agent import SUPPORTED_TARGETS
from agents.molecule_agent.feedback_evaluator import run_with_feedback
from agents.prediction_agent.agents.prediction_agent.agent import PredictionAgent


# --------------------------------------------------
# OUTPUT CONFIGURATION
# --------------------------------------------------

OUTPUT_DIR = BASE_DIR / "outputs" / "integrated"

HISTORY_DIR = OUTPUT_DIR / "history"

FAILURE_DIR = OUTPUT_DIR / "failed_runs"


# --------------------------------------------------
# SAVE JSON
# --------------------------------------------------

def save_json(data, path):

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    with open(path, "w", encoding="utf-8") as file:
        json.dump(data, file, indent=4)

    print(f"Saved: {path}")


# --------------------------------------------------
# INTEGRATED PIPELINE
# --------------------------------------------------

def run_pipeline(selected_target):

    if selected_target not in SUPPORTED_TARGETS:
        raise ValueError(
            f"Unsupported target. Choose from: "
            f"{list(SUPPORTED_TARGETS)}"
        )

    target_config = SUPPORTED_TARGETS[selected_target]

    target_key = selected_target.lower()

    target_data = {
        "disease": {
            "name": target_config["disease"]
        },
        "target": {
            "name": target_config["name"],
            "gene_symbol": target_config["gene_symbol"],
            "uniprot_id": target_config["uniprot_id"],
            "target_type": target_config["target_type"]
        }
    }

    print("\n" + "=" * 55)
    print("MOLECULENS INTEGRATED PIPELINE")
    print("=" * 55)


    # --------------------------------------------------
    # STEP 1: MOLECULE AGENT + FEEDBACK EVALUATOR
    # --------------------------------------------------

    print("\n[1/3] Running Molecule Agent and Feedback Evaluator...")

    feedback_result = run_with_feedback(target_data)

    evaluation_status = feedback_result["status"]

    print("\nFeedback cycle completed.")
    print("Evaluation status:", evaluation_status)
    print("Total attempts:", feedback_result["attempt_count"])
    print("Reason:", feedback_result["reason"])


    # --------------------------------------------------
    # STEP 2: EVALUATION GATE
    # --------------------------------------------------

    print("\n[2/3] Checking evaluation status...")

    if evaluation_status not in ("PASS", "WARNING"):

        print("\n" + "=" * 55)
        print("PIPELINE STOPPED")
        print("=" * 55)

        print("Molecule evaluation was not accepted.")
        print("Prediction Agent will not execute.")

        failure_result = {
            "agent": "MoleculeLensIntegratedPipeline",

            "cycle_id": feedback_result["cycle_id"],

            "status": "failed",

            "generated_at": datetime.now(
                timezone.utc
            ).isoformat(),

            "disease": target_data["disease"],

            "target": target_data["target"],

            "failed_stage": "molecule_evaluation",

            "reason": feedback_result["reason"],

            "feedback_evaluator": feedback_result,

            "prediction_agent": None
        }

        failure_path = (
            FAILURE_DIR /
            f"{target_key}_{feedback_result['cycle_id']}_failed.json"
        )

        save_json(failure_result, failure_path)

        return failure_result


    # Extract the final accepted Molecule Agent output
    molecule_result = feedback_result["molecule_output"]

    if not molecule_result:
        raise RuntimeError(
            "Accepted evaluation has no molecule output."
        )

    if molecule_result.get("status") != "success":
        raise RuntimeError(
            "Molecule Agent did not complete successfully."
        )

    print(
        f"Molecule Agent retrieved "
        f"{len(molecule_result['candidate_molecules'])} candidates."
    )

    if evaluation_status == "WARNING":
        print(
            "Proceeding with recorded evaluation warnings."
        )

    else:
        print("Molecule evaluation passed.")


    # --------------------------------------------------
    # STEP 3: PREDICTION AGENT
    # --------------------------------------------------

    print("\n[3/3] Running Prediction Agent...")

    if not TRAINING_DIR.exists():
        raise FileNotFoundError(
            f"Training directory not found: {TRAINING_DIR}"
        )

    prediction_agent = PredictionAgent(
        training_dir=str(TRAINING_DIR)
    )

    # Only the accepted molecule output is passed.
    prediction_result = prediction_agent.run(
        molecule_result
    )

    if prediction_result.get("status") != "success":
        raise RuntimeError(
            "Prediction Agent did not complete successfully."
        )


    # --------------------------------------------------
    # COMBINE ALL RESULTS
    # --------------------------------------------------

    integrated_result = {
        "agent": "MoleculeLensIntegratedPipeline",

        "run_id": molecule_result["run_id"],

        "cycle_id": feedback_result["cycle_id"],

        "status": "success",

        "generated_at": datetime.now(
            timezone.utc
        ).isoformat(),

        "disease": molecule_result["disease"],

        "target": molecule_result["target"],

        "molecule_agent": molecule_result,

        "feedback_evaluator": {
            "cycle_id": feedback_result["cycle_id"],

            "status": evaluation_status,

            "attempt_count": feedback_result["attempt_count"],

            "reason": feedback_result["reason"],

            "evaluation": feedback_result["evaluation"],

            "feedback": feedback_result["feedback"]
        },

        "prediction_agent": prediction_result,

        "final_summary": {
            "candidate_count": len(
                molecule_result["candidate_molecules"]
            ),

            "evaluation_status": evaluation_status,

            "evaluation_attempts": feedback_result["attempt_count"],

            "predicted_count": len(
                prediction_result["predictions"]
            ),

            "rejected_count": len(
                prediction_result["rejected_candidates"]
            ),

            "top_candidates": prediction_result["predictions"][:5]
        }
    }


    # --------------------------------------------------
    # SAVE PERMANENT HISTORY AND LATEST OUTPUT
    # --------------------------------------------------

    history_path = (
        HISTORY_DIR /
        f"{target_key}_{molecule_result['run_id']}.json"
    )

    latest_path = (
        OUTPUT_DIR /
        f"{target_key}_integrated_output.json"
    )

    save_json(integrated_result, history_path)
    save_json(integrated_result, latest_path)


    # --------------------------------------------------
    # FINAL PIPELINE SUMMARY
    # --------------------------------------------------

    print("\n" + "=" * 55)
    print("INTEGRATED PIPELINE COMPLETED")
    print("=" * 55)

    print("Target:", selected_target)

    print("Run ID:", molecule_result["run_id"])

    print("Feedback Cycle ID:", feedback_result["cycle_id"])

    print("Evaluation Status:", evaluation_status)

    print("Evaluation Attempts:", feedback_result["attempt_count"])

    print(
        "Candidates:",
        integrated_result["final_summary"]["candidate_count"]
    )

    print(
        "Predictions:",
        integrated_result["final_summary"]["predicted_count"]
    )

    print(
        "Rejected:",
        integrated_result["final_summary"]["rejected_count"]
    )

    print(
        "Top candidate:",
        prediction_result["predictions"][0]["name"]
        if prediction_result["predictions"]
        else "None"
    )

    return integrated_result


# --------------------------------------------------
# COMMAND LINE EXECUTION
# --------------------------------------------------

if __name__ == "__main__":

    parser = argparse.ArgumentParser(
        description=(
            "Run Molecule Agent, Feedback Evaluator "
            "and Prediction Agent."
        )
    )

    parser.add_argument(
        "--target",
        choices=sorted(SUPPORTED_TARGETS),
        default="BACE1",
        help="Target to process (BACE1 or DPP4)."
    )

    args = parser.parse_args()

    try:

        result = run_pipeline(args.target)

        if result.get("status") != "success":
            sys.exit(1)

    except Exception as error:

        print("\nIntegrated pipeline failed:")
        print(f"{type(error).__name__}: {error}")

        raise