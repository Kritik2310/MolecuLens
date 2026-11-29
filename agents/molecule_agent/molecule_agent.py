import requests
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path


# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = BASE_DIR / "outputs"

MAX_CANDIDATES = 10
REQUEST_TIMEOUT = 30

ACTIVITY_PAGE_SIZE = 100
MAX_ACTIVITY_PAGES = 10


# Supported test targets
SUPPORTED_TARGETS = {
    "BACE1": {
        "name": "BACE1",
        "gene_symbol": "BACE1",
        "uniprot_id": "P56817",
        "target_type": "protein",
        "disease": "Alzheimer's Disease"
    },
    "DPP4": {
        "name": "Dipeptidyl peptidase 4",
        "gene_symbol": "DPP4",
        "uniprot_id": "P27487",
        "target_type": "protein",
        "disease": "Type 2 Diabetes"
    }
}


# --------------------------------------------------
# SAVE JSON OUTPUT
# --------------------------------------------------

def save_json(data, output_path):

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with open(output_path, "w", encoding="utf-8") as file:
        json.dump(data, file, indent=4)

    print(f"\nOutput saved to: {output_path}")


# --------------------------------------------------
# FIND TARGET IN CHEMBL
# --------------------------------------------------

def find_chembl_target(uniprot_id, target_name):

    url = "https://www.ebi.ac.uk/chembl/api/data/target.json"

    params = {
        "target_components__accession": uniprot_id,
        "limit": 100
    }

    response = requests.get(
        url,
        params=params,
        timeout=REQUEST_TIMEOUT
    )

    response.raise_for_status()

    data = response.json()

    targets = data.get("targets", [])

    for target in targets:

        if target.get("target_type") == "SINGLE PROTEIN":

            print(
                "Matched ChEMBL target:",
                target["pref_name"],
                target["target_chembl_id"]
            )

            return target["target_chembl_id"]

    raise ValueError(
        f"No single-protein ChEMBL target found for "
        f"{target_name} (UniProt: {uniprot_id})"
    )


# --------------------------------------------------
# GET PUBCHEM DETAILS
# --------------------------------------------------

def get_pubchem_details(smiles):

    url = (
        "https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/"
        "smiles/property/Title,IUPACName/JSON"
    )

    params = {
        "smiles": smiles
    }

    response = requests.get(
        url,
        params=params,
        timeout=REQUEST_TIMEOUT
    )

    response.raise_for_status()

    data = response.json()

    properties = data["PropertyTable"]["Properties"][0]

    return {
        "pubchem_cid": properties.get("CID"),
        "name": properties.get("Title") or properties.get("IUPACName")
    }


# --------------------------------------------------
# GET CANDIDATE MOLECULES
# --------------------------------------------------

def get_candidate_molecules(
    chembl_target_id,
    excluded_ids=None,
    retained_candidates=None
):

    excluded_ids = set(excluded_ids or [])
    retained_candidates = retained_candidates or []

    url = "https://www.ebi.ac.uk/chembl/api/data/activity.json"

    molecules = {}

    # Retain previously accepted molecules
    for candidate in retained_candidates:

        chembl_id = candidate.get("chembl_id")

        if not chembl_id or chembl_id in excluded_ids:
            continue

        if len(molecules) >= MAX_CANDIDATES:
            break

        molecules[chembl_id] = candidate

        print(f"Retained molecule: {chembl_id}")

    retained_ids = set(molecules.keys())

    if excluded_ids:
        print("Excluded molecules:", sorted(excluded_ids))

    if len(molecules) >= MAX_CANDIDATES:
        return list(molecules.values())

    # Retrieve additional pages when necessary
    for page in range(MAX_ACTIVITY_PAGES):

        params = {
            "target_chembl_id": chembl_target_id,
            "limit": ACTIVITY_PAGE_SIZE,
            "offset": page * ACTIVITY_PAGE_SIZE,
            "order_by": "activity_id"
        }

        print(f"\nSearching ChEMBL activity page {page + 1}...")

        response = requests.get(
            url,
            params=params,
            timeout=REQUEST_TIMEOUT
        )

        response.raise_for_status()

        data = response.json()

        activities = data.get("activities", [])

        if not activities:
            break

        for activity in activities:

            chembl_id = activity.get("molecule_chembl_id")
            smiles = activity.get("canonical_smiles")

            if not chembl_id or not smiles:
                continue

            # Do not retrieve rejected molecules again
            if chembl_id in excluded_ids:
                continue

            # Retained molecules already have their evidence
            if chembl_id in retained_ids:
                continue

            # Add new unique candidates
            if chembl_id not in molecules:

                if len(molecules) >= MAX_CANDIDATES:
                    continue

                try:
                    pubchem_details = get_pubchem_details(smiles)

                except requests.RequestException as error:
                    print(
                        f"PubChem request failed for {chembl_id}: {error}"
                    )
                    pubchem_details = {}

                except (KeyError, IndexError, ValueError) as error:
                    print(
                        f"Could not enrich {chembl_id} using PubChem: {error}"
                    )
                    pubchem_details = {}

                molecules[chembl_id] = {
                    "name": pubchem_details.get("name") or chembl_id,
                    "chembl_id": chembl_id,
                    "pubchem_cid": pubchem_details.get("pubchem_cid"),
                    "smiles": smiles,
                    "source": "ChEMBL",
                    "activity_records": []
                }

                print(f"Retrieved molecule: {chembl_id}")

            # Preserve experimental evidence
            activity_record = {
                "activity_id": activity.get("activity_id"),
                "target_chembl_id": activity.get("target_chembl_id"),
                "standard_type": activity.get("standard_type"),
                "standard_relation": activity.get("standard_relation"),
                "standard_value": activity.get("standard_value"),
                "standard_units": activity.get("standard_units"),
                "pchembl_value": activity.get("pchembl_value"),
                "assay_chembl_id": activity.get("assay_chembl_id"),
                "assay_type": activity.get("assay_type"),
                "confidence_score": activity.get("confidence_score"),
                "document_chembl_id": activity.get("document_chembl_id")
            }

            molecules[chembl_id]["activity_records"].append(
                activity_record
            )

        # Stop once enough candidates have been collected
        if len(molecules) >= MAX_CANDIDATES:
            break

        # Stop if ChEMBL has no additional pages
        if not data.get("page_meta", {}).get("next"):
            break

    if not molecules:
        raise ValueError(
            "No usable candidate molecules were retrieved."
        )

    if len(molecules) < MAX_CANDIDATES:
        print(
            f"Warning: Only {len(molecules)} out of "
            f"{MAX_CANDIDATES} candidates were retrieved."
        )

    return list(molecules.values())


# --------------------------------------------------
# MOLECULE AGENT
# --------------------------------------------------

def molecule_agent(
    target_data,
    excluded_ids=None,
    retained_candidates=None
):

    if not isinstance(target_data, dict):
        raise ValueError("Target input must be a JSON object.")

    target = target_data.get("target", {})
    disease = target_data.get("disease", {})

    if not isinstance(target, dict):
        raise ValueError("Target must be a JSON object.")

    if not isinstance(disease, dict):
        raise ValueError("Disease must be a JSON object.")

    excluded_ids = set(excluded_ids or [])
    retained_candidates = retained_candidates or []

    required_fields = [
        "name",
        "gene_symbol",
        "uniprot_id",
        "target_type"
    ]

    for field in required_fields:

        if not target.get(field):
            raise ValueError(
                f"Missing required target field: {field}"
            )

    if not disease.get("name"):
        raise ValueError("Missing disease name.")

    print("\nStarting Molecule Agent...")
    print("Target:", target["name"])
    print("Disease:", disease["name"])

    chembl_id = find_chembl_target(
        target["uniprot_id"],
        target["name"]
    )

    print("ChEMBL Target ID:", chembl_id)

    candidate_molecules = get_candidate_molecules(
        chembl_target_id=chembl_id,
        excluded_ids=excluded_ids,
        retained_candidates=retained_candidates
    )

    print("Candidate molecules:", len(candidate_molecules))

    retained_ids = {
        candidate.get("chembl_id")
        for candidate in retained_candidates
        if candidate.get("chembl_id")
    }

    retained_count = sum(
        candidate["chembl_id"] in retained_ids
        for candidate in candidate_molecules
    )

    return {
        "agent": "MoleculeAgent",

        "run_id": (
            "run_" +
            datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
            + "_" + uuid.uuid4().hex[:6]
        ),

        "status": "success",

        "objective": (
            "Find candidate molecules that may interact "
            "with the identified disease-associated target."
        ),

        "disease": {
            "name": disease["name"]
        },

        "target": {
            "name": target["name"],
            "gene_symbol": target["gene_symbol"],
            "uniprot_id": target["uniprot_id"],
            "target_type": target["target_type"],
            "chembl_target_id": chembl_id
        },

        "candidate_count": len(candidate_molecules),

        "candidate_molecules": candidate_molecules,

        "retrieval_summary": {
            "requested_candidates": MAX_CANDIDATES,
            "retrieved_candidates": len(candidate_molecules),
            "excluded_ids": sorted(excluded_ids),
            "retained_candidates": retained_count,
            "new_candidates": (
                len(candidate_molecules) - retained_count
            )
        },

        "provenance": {
            "source": "ChEMBL",
            "enrichment_source": "PubChem",
            "chembl_target_id": chembl_id,
            "retrieved_at": datetime.now(timezone.utc).isoformat()
        }
    }


# --------------------------------------------------
# MAIN EXECUTION
# --------------------------------------------------

if __name__ == "__main__":

    # Change this to DPP4 when you want to test DPP4.
    selected_target = "BACE1"

    if selected_target not in SUPPORTED_TARGETS:
        raise ValueError(
            f"Unsupported target. Choose from: "
            f"{list(SUPPORTED_TARGETS.keys())}"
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

    try:

        result = molecule_agent(target_data)

        print("\nMolecule Agent Result:")
        print(json.dumps(result, indent=4))

        # Save a permanent copy of this experiment
        history_path = (
            OUTPUT_DIR
            / "history"
            / f"{selected_target.lower()}_{result['run_id']}.json"
        )

        save_json(result, history_path)

        # Maintain the latest output for integration
        latest_path = (
            OUTPUT_DIR
            / f"{selected_target.lower()}_molecule_output.json"
        )

        save_json(result, latest_path)

    except (requests.RequestException, ValueError, KeyError) as error:
        print("\nMolecule Agent failed:")
        print(error)