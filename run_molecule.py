import argparse
import json
import sys
from pathlib import Path

from agents.molecule_agent.molecule_agent import (
    SUPPORTED_TARGETS,
    OUTPUT_DIR,
    save_json
)

from agents.molecule_agent.feedback_evaluator import (
    run_with_feedback
)


# --------------------------------------------------
# LOAD INPUT
# --------------------------------------------------

def load_target_data(args):

    # Dynamic JSON input
    if args.input:

        input_path = Path(args.input)

        if not input_path.is_file():
            raise FileNotFoundError(
                f"Input file not found: {input_path}"
            )

        with open(input_path, "r", encoding="utf-8") as file:
            return json.load(file)

    # Preconfigured target
    selected_target = args.target or "BACE1"

    config = SUPPORTED_TARGETS[selected_target]

    return {
        "disease": {
            "name": config["disease"]
        },
        "target": {
            "name": config["name"],
            "gene_symbol": config["gene_symbol"],
            "uniprot_id": config["uniprot_id"],
            "target_type": config["target_type"]
        }
    }


# --------------------------------------------------
# MAIN EXECUTION
# --------------------------------------------------

def main():

    parser = argparse.ArgumentParser(
        description="Run Molecule Agent with automatic feedback."
    )

    input_group = parser.add_mutually_exclusive_group()

    input_group.add_argument(
        "--target",
        choices=sorted(SUPPORTED_TARGETS),
        help="Use a preconfigured target."
    )

    input_group.add_argument(
        "--input",
        help="Path to a dynamic JSON input file."
    )

    args = parser.parse_args()

    # Load input
    target_data = load_target_data(args)

    # Run Molecule Agent with feedback
    result = run_with_feedback(target_data)

    print("\n" + "=" * 50)
    print("MOLECULE AGENT SUMMARY")
    print("=" * 50)

    print("Evaluation Status:", result["status"])
    print("Total Attempts:", result["attempt_count"])
    print("Reason:", result["reason"])

    # Stop if evaluation fails
    if result["status"] not in ("PASS", "WARNING"):

        print("Molecule Agent cycle failed.")
        sys.exit(1)

    # Extract accepted output
    molecule_output = result["molecule_output"]

    target_key = molecule_output["target"]["gene_symbol"].lower()

    target_key = "".join(
        char if char.isalnum() or char in "-_" else "_"
        for char in target_key
    )

    run_id = molecule_output["run_id"]

    # Save permanent history
    save_json(
        molecule_output,
        OUTPUT_DIR / "history" /
        f"{target_key}_{run_id}.json"
    )

    # Save latest successful output
    save_json(
        molecule_output,
        OUTPUT_DIR /
        f"{target_key}_molecule_output.json"
    )

    print("Target:", molecule_output["target"]["gene_symbol"])

    print(
        "Candidates:",
        len(molecule_output["candidate_molecules"])
    )

    print("Molecule Agent completed successfully.")


# --------------------------------------------------
# ENTRY POINT
# --------------------------------------------------

if __name__ == "__main__":

    try:
        main()

    except Exception as error:
        print(f"\nError: {error}")
        sys.exit(1)