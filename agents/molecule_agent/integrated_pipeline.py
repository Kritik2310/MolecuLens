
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

PREDICTION_PACKAGE_ROOT = PROJECT_ROOT / "agents" / "prediction_agent"
TRAINING_DIR = PROJECT_ROOT / "data" / "sample"

# Make the Prediction Agent package importable.
sys.path.insert(0, str(PREDICTION_PACKAGE_ROOT))

from agents.molecule_agent.molecule_agent import SUPPORTED_TARGETS, molecule_agent
from agents.prediction_agent.agent import PredictionAgent


# --------------------------------------------------
# OUTPUT CONFIGURATION
# --------------------------------------------------

OUTPUT_DIR = BASE_DIR / "outputs" / "integrated"
HISTORY_DIR = OUTPUT_DIR / "history"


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
            f"Unsupported target. Choose from: {list(SUPPORTED_TARGETS)}"
        )

    if not TRAINING_DIR.exists():
        raise FileNotFoundError(
            f"Training directory not found: {TRAINING_DIR}"
        )

    target_config = SUPPORTED_TARGETS[selected_target]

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

    # STEP 1: Molecule Agent
    print("\n[1/2] Running Molecule Agent...")

    molecule_result = molecule_agent(target_data)

    if molecule_result.get("status") != "success":
        raise RuntimeError("Molecule Agent did not complete successfully.")

    print(
        f"Molecule Agent retrieved "
        f"{len(molecule_result['candidate_molecules'])} candidates."
    )

    # STEP 2: Prediction Agent
    print("\n[2/2] Running Prediction Agent...")

    prediction_agent = PredictionAgent(
        training_dir=str(TRAINING_DIR)
    )

    # Direct Python dictionary handoff.
    prediction_result = prediction_agent.run(molecule_result)

    if prediction_result.get("status") != "success":
        raise RuntimeError("Prediction Agent did not complete successfully.")

    # STEP 3: Combine results
    integrated_result = {
        "agent": "MoleculeLensIntegratedPipeline",
        "run_id": molecule_result["run_id"],
        "status": "success",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "disease": molecule_result["disease"],
        "target": molecule_result["target"],
        "molecule_agent": molecule_result,
        "prediction_agent": prediction_result,
        "final_summary": {
            "candidate_count": len(
                molecule_result["candidate_molecules"]
            ),
            "predicted_count": len(
                prediction_result["predictions"]
            ),
            "rejected_count": len(
                prediction_result["rejected_candidates"]
            ),
            "top_candidates": prediction_result["predictions"][:5]
        }
    }

    # STEP 4: Save permanent run history and latest output.
    target_key = selected_target.lower()

    history_path = (
        HISTORY_DIR /
        f"{target_key}_{molecule_result['run_id']}.json"
    )

    latest_path = OUTPUT_DIR / f"{target_key}_integrated_output.json"

    save_json(integrated_result, history_path)
    save_json(integrated_result, latest_path)

    print("\n" + "=" * 55)
    print("INTEGRATED PIPELINE COMPLETED")
    print("=" * 55)
    print("Target:", selected_target)
    print("Run ID:", molecule_result["run_id"])
    print("Candidates:", integrated_result["final_summary"]["candidate_count"])
    print("Predictions:", integrated_result["final_summary"]["predicted_count"])
    print("Rejected:", integrated_result["final_summary"]["rejected_count"])
    print("Top candidate:", (
        prediction_result["predictions"][0]["name"]
        if prediction_result["predictions"]
        else "None"
    ))

    return integrated_result


# --------------------------------------------------
# COMMAND LINE EXECUTION
# --------------------------------------------------

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Run the integrated Molecule and Prediction Agents."
    )

    parser.add_argument(
        "--target",
        choices=sorted(SUPPORTED_TARGETS),
        default="BACE1",
        help="Target to process (BACE1 or DPP4)."
    )

    args = parser.parse_args()

    try:
        run_pipeline(args.target)

    except Exception as error:
        print("\nIntegrated pipeline failed:")
        print(f"{type(error).__name__}: {error}")
        raise
