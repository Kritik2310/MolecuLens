import argparse
import sys

from agents.molecule_agent.integrated_pipeline import run_pipeline

from agents.molecule_agent.molecule_agent import SUPPORTED_TARGETS


def main():

    parser = argparse.ArgumentParser(
        description="Run the Molecule and Prediction pipeline."
    )

    parser.add_argument(
        "--target",
        choices=sorted(SUPPORTED_TARGETS),
        default="BACE1"
    )

    args = parser.parse_args()

    result = run_pipeline(args.target)

    if result.get("status") != "success":
        sys.exit(1)


if __name__ == "__main__":
    main()