
from rdkit import Chem
from rdkit.Chem import Descriptors, Crippen, rdMolDescriptors
from rdkit.Chem import DataStructs
from rdkit.Chem import rdFingerprintGenerator

from datetime import datetime, timezone
from pathlib import Path
import json
import math
import uuid
import requests


# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

MAX_RETRIES = 3
EVALUATOR_VERSION = "1.1"
SIMILARITY_THRESHOLD = 0.85

REQUIRED_INPUT_FIELDS = [
    "disease",
    "target"
]

REQUIRED_TARGET_FIELDS = [
    "name",
    "gene_symbol",
    "uniprot_id",
    "target_type"
]

REQUIRED_CANDIDATE_FIELDS = [
    "name",
    "chembl_id",
    "smiles",
    "source"
]

PROPERTY_RANGES = {
    "molecular_weight": (100, 900),
    "logp": (-5, 10),
    "tpsa": (0, 250)
}
FEEDBACK_ACTIONS = {
    "output_structure": "Correct the output structure.",

    "input_completeness": "Provide complete disease and target information.",

    "candidate_completeness": "Retrieve missing candidate information or replace the candidate.",

    "missing_metadata": "Retrieve missing molecular metadata.",

    "smiles_validity": "Retrieve a valid SMILES structure or replace the candidate.",

    "duplicate_detection": "Replace duplicate molecules with unique candidates.",

    "molecular_properties": "Prefer candidates within molecular property screening ranges.",

    "scientific_evidence": "Retrieve candidates with complete target-matched experimental activity records.",

    "molecular_diversity": "Prefer structurally diverse candidates."
}

# --------------------------------------------------
# 1. INPUT COMPLETENESS
# --------------------------------------------------


def validate_input(data):

    issues = []

    if not isinstance(data, dict):
        return {
            "status": "FAIL",
            "issues": ["Input must be a JSON object."]
        }

    # Validate disease information
    disease = data.get("disease")

    if not isinstance(disease, dict) or not disease.get("name"):
        issues.append("Missing or invalid disease name.")

    # Validate target information
    target = data.get("target")

    if not isinstance(target, dict):
        issues.append("Target must be a JSON object.")

    else:
        for field in REQUIRED_TARGET_FIELDS:

            if not target.get(field):
                issues.append(f"Missing target field: {field}")

    return {
        "status": "FAIL" if issues else "PASS",
        "issues": issues
    }



# --------------------------------------------------
# 2. CANDIDATE COMPLETENESS
# --------------------------------------------------

def validate_candidate_completeness(candidate):

    issues = []

    if not isinstance(candidate, dict):
        return {
            "status": "FAIL",
            "issues": ["Candidate must be a JSON object."]
        }

    for field in REQUIRED_CANDIDATE_FIELDS:

        if not candidate.get(field):
            issues.append(f"Missing required field: {field}")

    return {
        "status": "FAIL" if issues else "PASS",
        "issues": issues
    }


# --------------------------------------------------
# 3. MISSING METADATA
# --------------------------------------------------

def check_missing_metadata(candidate):

    optional_fields = [
    "pubchem_cid"
]

    missing = []

    for field in optional_fields:

        if candidate.get(field) is None:
            missing.append(field)

    return {
        "status": "WARNING" if missing else "PASS",
        "missing_fields": missing
    }

# --------------------------------------------------
# 4. SMILES VALIDATION
# --------------------------------------------------

def validate_smiles(candidate):

    smiles = candidate.get("smiles")

    if not isinstance(smiles, str) or not smiles.strip():
        return {
            "status": "FAIL",
            "canonical_smiles": None,
            "issues": ["SMILES is missing."]
        }

    molecule = Chem.MolFromSmiles(smiles)

    if molecule is None:
        return {
            "status": "FAIL",
            "canonical_smiles": None,
            "issues": ["Invalid SMILES structure."]
        }

    canonical_smiles = Chem.MolToSmiles(
        molecule,
        canonical=True
    )

    return {
        "status": "PASS",
        "canonical_smiles": canonical_smiles,
        "issues": []
    }


# --------------------------------------------------
# 5. DUPLICATE DETECTION
# --------------------------------------------------

def detect_duplicates(candidates):

    seen_smiles = {}
    duplicates = []

    for index, candidate in enumerate(candidates):

        result = validate_smiles(candidate)

        canonical_smiles = result.get("canonical_smiles")

        if not canonical_smiles:
            continue

        if canonical_smiles in seen_smiles:

            duplicates.append({
                "candidate_index": index,
                "duplicate_of_index": seen_smiles[canonical_smiles],
                "chembl_id": candidate.get("chembl_id")
            })

        else:
            seen_smiles[canonical_smiles] = index

    return {
        "status": "WARNING" if duplicates else "PASS",
        "duplicate_count": len(duplicates),
        "duplicates": duplicates
    }

# --------------------------------------------------
# 6. MOLECULAR PROPERTY EVALUATION
# --------------------------------------------------

def evaluate_molecular_properties(candidate):

    smiles = candidate.get("smiles")

    molecule = Chem.MolFromSmiles(smiles) if smiles else None

    if molecule is None:
        return {
            "status": "FAIL",
            "properties": {},
            "issues": ["Cannot calculate properties for invalid SMILES."]
        }

    # Calculate molecular properties
    properties = {
        "molecular_weight": round(Descriptors.MolWt(molecule), 2),
        "logp": round(Crippen.MolLogP(molecule), 2),
        "tpsa": round(rdMolDescriptors.CalcTPSA(molecule), 2),
        "hbd": rdMolDescriptors.CalcNumHBD(molecule),
        "hba": rdMolDescriptors.CalcNumHBA(molecule)
    }

    issues = []

    # Check configured property ranges
    for property_name, limits in PROPERTY_RANGES.items():

        value = properties[property_name]
        minimum, maximum = limits

        if not minimum <= value <= maximum:
            issues.append(
                f"{property_name} outside screening range: {value}"
            )

    # Lipinski Rule of Five
    violations = 0

    if properties["molecular_weight"] > 500:
        violations += 1

    if properties["logp"] > 5:
        violations += 1

    if properties["hbd"] > 5:
        violations += 1

    if properties["hba"] > 10:
        violations += 1

    properties["lipinski_violations"] = violations

    if violations > 1:
        issues.append(
            f"Lipinski Rule of Five: {violations} violations"
        )

    return {
        "status": "WARNING" if issues else "PASS",
        "properties": properties,
        "issues": issues
    }

# --------------------------------------------------
# 7. SCIENTIFIC EVIDENCE EVALUATION
# --------------------------------------------------

def evaluate_scientific_evidence(candidate, target):

    activity_records = candidate.get("activity_records", [])
    target_chembl_id = target.get("chembl_target_id")

    issues = []

    if not isinstance(activity_records, list) or not activity_records:
        return {
            "status": "FAIL",
            "evidence_level": "NO EVIDENCE",
            "total_records": 0,
            "usable_records": 0,
            "issues": ["No experimental activity records found."]
        }

    matching_records = []
    usable_records = []

    for record in activity_records:

        # Check whether the evidence belongs to the selected target
        if not isinstance(record, dict) or not target_chembl_id or record.get("target_chembl_id") != target_chembl_id:
            continue

        matching_records.append(record)

        # Check whether the record contains a measurable result
        activity_type = record.get("standard_type")
        activity_value = record.get("standard_value")
        activity_units = record.get("standard_units")
        assay_id = record.get("assay_chembl_id")

        try:
            numeric_value = float(activity_value)
        except (TypeError, ValueError):
            numeric_value = None

        if (
            activity_type
            and numeric_value is not None
            and math.isfinite(numeric_value)
            and activity_units
            and assay_id
        ):
            usable_records.append(record)

    if not matching_records:
        return {
            "status": "FAIL",
            "evidence_level": "TARGET MISMATCH",
            "total_records": len(activity_records),
            "usable_records": 0,
            "issues": [
                "No activity records matched the selected target."
            ]
        }

    if not usable_records:

        issues.append(
            "Matching activity records exist, but complete "
            "experimental measurements are unavailable."
        )

        evidence_level = "INCOMPLETE EVIDENCE"
        status = "WARNING"

    else:

        evidence_level = "USABLE EVIDENCE"
        status = "PASS"

    return {
        "status": status,
        "evidence_level": evidence_level,
        "total_records": len(activity_records),
        "matching_records": len(matching_records),
        "usable_records": len(usable_records),
        "issues": issues
    }
def evaluate_molecular_diversity(candidates):
    fingerprints = []
    similar_pairs = []

    generator = rdFingerprintGenerator.GetMorganGenerator(
    radius=2,
    fpSize=2048,
    includeChirality=True
)

    for candidate in candidates:
        smiles = candidate.get("smiles")

        if not isinstance(smiles, str) or not smiles.strip():
            continue

        mol = Chem.MolFromSmiles(smiles)

        if mol is None:
            continue

        fingerprints.append({
            "chembl_id": candidate.get("chembl_id"),
            "fingerprint": generator.GetFingerprint(mol)
        })

    for i in range(len(fingerprints)):
        for j in range(i + 1, len(fingerprints)):

            similarity = DataStructs.TanimotoSimilarity(
                fingerprints[i]["fingerprint"],
                fingerprints[j]["fingerprint"]
            )

            if similarity >= SIMILARITY_THRESHOLD:
                similar_pairs.append({
                    "molecule_1": fingerprints[i]["chembl_id"],
                    "molecule_2": fingerprints[j]["chembl_id"],
                    "similarity": round(similarity, 3)
                })

    return {
        "status": "WARNING" if similar_pairs or len(fingerprints) < 2 else "PASS",
        "evaluated_molecules": len(fingerprints),
        "similarity_threshold": SIMILARITY_THRESHOLD,
        "similar_pairs": similar_pairs,
        "issues": (
            ["Not enough valid molecules to assess diversity."]
            if len(fingerprints) < 2 else
            ["Highly similar molecules detected."]
            if similar_pairs else []
        )
    }
def validate_output_structure(data):
    issues = []

    if not isinstance(data, dict):
        return {
            "status": "FAIL",
            "issues": ["Output must be a JSON object."]
        }

    candidates = data.get("candidate_molecules")

    if not isinstance(candidates, list):
        issues.append("Candidate molecules must be a list.")

    elif not candidates:
        issues.append("No candidate molecules found.")

    else:
        for index, candidate in enumerate(candidates):
            if not isinstance(candidate, dict):
                issues.append(
                    f"Candidate {index + 1} has an invalid structure."
                )

        reported_count = data.get("candidate_count")

        if reported_count is not None:
            if reported_count != len(candidates):
                issues.append("Candidate count mismatch.")

    return {
        "status": "FAIL" if issues else "PASS",
        "issues": issues
    }
def determine_overall_status(results):
    statuses = [result["status"] for result in results]

    if "FAIL" in statuses:
        return "FAIL"

    if "WARNING" in statuses:
        return "WARNING"

    return "PASS"
def evaluate_molecule_output(data):
    results = []

    # 1. Validate output structure and input
    results.append({
        "check": "output_structure",
        **validate_output_structure(data)
    })

    results.append({
        "check": "input_completeness",
        **validate_input(data)
    })

    # Stop if basic validation fails
    if determine_overall_status(results) == "FAIL":
        return {
            "status": "FAIL",
            "results": results
        }

    candidates = data["candidate_molecules"]
    target = data["target"]
    if not target.get("chembl_target_id"):
        results.append({"check": "output_structure", "status": "FAIL",
                        "issues": ["Missing ChEMBL target ID."]})
        return {"status": "FAIL", "results": results}

    # 2. Evaluate individual molecules
    for index, candidate in enumerate(candidates):
        molecule_id = candidate.get("chembl_id")

        checks = {
            "candidate_completeness": validate_candidate_completeness(candidate),
            "missing_metadata": check_missing_metadata(candidate),
            "smiles_validity": validate_smiles(candidate)
        }

        if checks["smiles_validity"]["status"] == "PASS":
            checks["molecular_properties"] = evaluate_molecular_properties(candidate)

        checks["scientific_evidence"] = evaluate_scientific_evidence(
            candidate, target
        )

        for check_name, result in checks.items():
            results.append({
                "check": check_name,
                "molecule_id": molecule_id,
                "candidate_index": index,
                **result
            })

    # 3. Evaluate the complete candidate set
    results.append({
        "check": "duplicate_detection",
        **detect_duplicates(candidates)
    })

    results.append({
        "check": "molecular_diversity",
        **evaluate_molecular_diversity(candidates)
    })

    # 4. Determine overall status
    overall_status = determine_overall_status(results)

    return {
        "evaluator_version": EVALUATOR_VERSION,
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
        "status": overall_status,
        "candidate_count": len(candidates),
        "summary": {
            "passed": sum(r["status"] == "PASS" for r in results),
            "warnings": sum(r["status"] == "WARNING" for r in results),
            "failed": sum(r["status"] == "FAIL" for r in results)
        },
        "results": results
    }
def generate_feedback(evaluation):
    feedback = []

    for result in evaluation["results"]:

        if result["status"] == "PASS":
            continue

        check = result["check"]

        feedback.append({
            "check": check,
            "status": result["status"],
            "molecule_id": result.get("molecule_id"),
            "issues": result.get("issues", []),
            "candidate_index": result.get("candidate_index"),
            "details": {key: result[key] for key in ("duplicates", "missing_fields", "similar_pairs") if key in result},
            "action": FEEDBACK_ACTIONS.get(
                check, "Review and correct the identified issue."
            )
        })

    return {
        "overall_status": evaluation["status"],
        "retry_required": evaluation["status"] == "FAIL",
        "total_feedback": len(feedback),
        "feedback": feedback
    }



# --------------------------------------------------
# 10. AUTOMATIC FEEDBACK INTERPRETATION
# --------------------------------------------------

def build_retry_plan(data, evaluation, excluded_ids=None):
    excluded = set(excluded_ids or [])
    rejected_indexes = set()
    failures = [r for r in evaluation["results"] if r["status"] == "FAIL"]

    # Invalid upstream input cannot be repaired by replacing molecules.
    if any(r["check"] == "input_completeness" for r in failures):
        return {"retryable": False, "reason": "Invalid target or disease input."}

    candidates = data.get("candidate_molecules", [])
    if not isinstance(candidates, list):
        candidates = []

    # A malformed output requires fresh retrieval.
    if any(r["check"] == "output_structure" for r in failures):
        for candidate in candidates:
            if isinstance(candidate, dict) and candidate.get("chembl_id"):
                excluded.add(candidate["chembl_id"])
        return {"retryable": True, "excluded_ids": sorted(excluded),
                "retained_candidates": []}

    for result in failures:
        index = result.get("candidate_index")
        if index is None:
            return {"retryable": False, "reason": "Unmapped evaluation failure."}
        rejected_indexes.add(index)
        molecule_id = result.get("molecule_id")
        if molecule_id:
            excluded.add(molecule_id)

    retained = [candidate for index, candidate in enumerate(candidates)
                if index not in rejected_indexes
                and candidate.get("chembl_id") not in excluded]

    return {"retryable": bool(rejected_indexes),
            "excluded_ids": sorted(excluded),
            "retained_candidates": retained}


# --------------------------------------------------
# 11. AUTOMATIC RETRY CYCLE AND HISTORY
# --------------------------------------------------

def run_with_feedback(target_data):
    from .molecule_agent import molecule_agent, save_json, OUTPUT_DIR

    cycle_id = uuid.uuid4().hex
    history_dir = OUTPUT_DIR / "feedback_history" / cycle_id
    excluded_ids = []
    retained_candidates = []
    attempts = []
    data = None
    evaluation = None
    feedback = None

    def finish(status, reason):
        result = {
            "cycle_id": cycle_id,
            "status": status,
            "reason": reason,
            "attempt_count": len(attempts),
            "molecule_output": data,
            "evaluation": evaluation,
            "feedback": feedback,
            "attempts": attempts
        }
        save_json(result, history_dir / "cycle_summary.json")
        return result

    # Validate the original upstream input before any API calls.
    input_check = validate_input(target_data)
    if input_check["status"] == "FAIL":
        evaluation = {"status": "FAIL", "results": [
            {"check": "input_completeness", **input_check}]}
        feedback = generate_feedback(evaluation)
        return finish("FAIL", "Invalid upstream input.")

    for attempt in range(1, MAX_RETRIES + 1):
        print(f"\nMolecule evaluation attempt {attempt}/{MAX_RETRIES}")
        data = None
        evaluation = None
        feedback = None
        try:
            data = molecule_agent(target_data, excluded_ids=excluded_ids,
                                  retained_candidates=retained_candidates)
        except (requests.RequestException, ValueError, KeyError) as error:
            record = {"attempt": attempt, "status": "FAIL", "error": str(error)}
            attempts.append(record)
            save_json(record, history_dir / f"attempt_{attempt}.json")
            return finish("FAIL", "Retrieval error; candidate correction stopped.")

        evaluation = evaluate_molecule_output(data)
        feedback = generate_feedback(evaluation)
        record = {"attempt": attempt, "status": evaluation["status"],
                  "run_id": data.get("run_id"), "molecule_output": data,
                  "evaluation": evaluation, "feedback": feedback}
        attempts.append(record)
        save_json(record, history_dir / f"attempt_{attempt}.json")

        if evaluation["status"] in ("PASS", "WARNING"):
            return finish(evaluation["status"], "Evaluation accepted.")

        if attempt == MAX_RETRIES:
            break

        plan = build_retry_plan(data, evaluation, excluded_ids)
        if not plan["retryable"]:
            return finish("FAIL", plan.get("reason", "No actionable correction."))

        excluded_ids = plan["excluded_ids"]
        retained_candidates = plan["retained_candidates"]
        print("Rejected IDs:", excluded_ids)
        print("Retained candidates:", len(retained_candidates))

    return finish("FAIL", "Maximum attempts reached.")
