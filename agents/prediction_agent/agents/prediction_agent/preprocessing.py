"""Input validation and molecular feature preparation for MolecuLens.

The implementation deliberately reuses the original featurizer module so
existing RDKit descriptor and Morgan-fingerprint behavior stays consistent.
"""

from __future__ import annotations

from typing import Any

from rdkit import DataStructs

from .config import SUPPORTED_TARGETS
from .featurizer import (
    MORGAN_BITS,
    MORGAN_RADIUS,
    canonical_smiles,
    descriptors_as_dict,
    mol_from_smiles,
    morgan_vector,
    morgan_fingerprint,
)


class MoleculePreprocessor:
    """Validate Molecule Agent output and prepare candidate-level features."""

    def validate_input(self, input_data: dict[str, Any]) -> tuple[str, str, list[Any]]:
        if not isinstance(input_data, dict):
            raise ValueError("Prediction Agent input must be a JSON object.")

        target_data = input_data.get("target") or {}
        if not isinstance(target_data, dict):
            raise ValueError("target must be a JSON object.")

        target_value = target_data.get("gene_symbol") or target_data.get("name")
        if not target_value:
            raise ValueError("Input must contain target.name or target.gene_symbol.")

        target = str(target_value).strip().upper()
        if target not in SUPPORTED_TARGETS:
            raise ValueError(
                f"Unsupported target '{target_value}'. "
                f"Supported targets: {sorted(SUPPORTED_TARGETS)}"
            )

        disease_data = input_data.get("disease") or {}
        if isinstance(disease_data, dict):
            disease = disease_data.get("name")
        elif isinstance(disease_data, str):
            disease = disease_data
        else:
            disease = None

        if not disease:
            # Preserve the original target-specific fallback behavior.
            from .config import TARGET_CONFIG

            disease = TARGET_CONFIG[target]["disease"]

        candidates = input_data.get("candidate_molecules", [])
        if not isinstance(candidates, list) or not candidates:
            raise ValueError("candidate_molecules must be a non-empty list.")

        return target, str(disease), candidates

    @staticmethod
    def validate_smiles(smiles: Any) -> str:
        """Return canonical SMILES or raise ValueError for invalid input."""
        if not isinstance(smiles, str) or not smiles.strip():
            raise ValueError("Missing or empty SMILES.")
        return canonical_smiles(smiles)

    @staticmethod
    def calculate_features(canonical: str) -> dict[str, Any]:
        """Calculate the original six descriptors and Morgan fingerprint metadata."""
        mol = mol_from_smiles(canonical)
        fingerprint = morgan_vector(mol)
        return {
            "descriptors": descriptors_as_dict(canonical),
            "fingerprint": {
                "type": "Morgan",
                "radius": MORGAN_RADIUS,
                "n_bits": MORGAN_BITS,
                "on_bits": int(fingerprint.sum()),
            },
        }

    def prepare(self, input_data: dict[str, Any]) -> dict[str, Any]:
        """Prepare valid unique candidates and retain per-input rejection details."""
        target, disease, candidates = self.validate_input(input_data)
        prepared_candidates: list[dict[str, Any]] = []
        rejected_candidates: list[dict[str, Any]] = []
        seen_smiles: dict[str, str] = {}

        for index, candidate in enumerate(candidates, start=1):
            if not isinstance(candidate, dict):
                rejected_candidates.append({
                    "input_index": index,
                    "name": None,
                    "reason": "Candidate must be a JSON object.",
                })
                continue

            name = candidate.get("name")
            candidate_id = (
                candidate.get("candidate_id")
                or candidate.get("chembl_id")
                or candidate.get("pubchem_cid")
                or f"CANDIDATE_{index:03d}"
            )
            raw_smiles = candidate.get("smiles")

            try:
                canonical = self.validate_smiles(raw_smiles)
                if canonical in seen_smiles:
                    rejected_candidates.append({
                        "input_index": index,
                        "candidate_id": str(candidate_id),
                        "name": name,
                        "smiles": canonical,
                        "reason": "Duplicate molecular structure after canonicalization.",
                        "duplicate_of": seen_smiles[canonical],
                    })
                    continue

                features = self.calculate_features(canonical)
                seen_smiles[canonical] = str(candidate_id)

                prepared_candidates.append({
                    "input_index": index,
                    "candidate_id": str(candidate_id),
                    "name": name,
                    "chembl_id": candidate.get("chembl_id"),
                    "pubchem_cid": candidate.get("pubchem_cid"),
                    "smiles": canonical,
                    "descriptors": features["descriptors"],
                    "fingerprint": features["fingerprint"],
                    "source": candidate.get("source"),
                    "original_candidate": candidate,
                })

            except ValueError as exc:
                rejected_candidates.append({
                    "input_index": index,
                    "candidate_id": str(candidate_id),
                    "name": name,
                    "reason": str(exc),
                })

        return {
            "target": target,
            "disease": disease,
            "input_candidate_count": len(candidates),
            "prepared_candidates": prepared_candidates,
            "rejected_candidates": rejected_candidates,
            "input_provenance": input_data.get("provenance", {}),
            "run_id": input_data.get("run_id"),
            "target_data": input_data.get("target", {}),
        }


def tanimoto_similarity(smiles_a: str, smiles_b: str) -> float:
    """Calculate Morgan-fingerprint Tanimoto similarity for two SMILES."""
    mol_a = mol_from_smiles(smiles_a)
    mol_b = mol_from_smiles(smiles_b)
    fp_a = morgan_fingerprint(mol_a)
    fp_b = morgan_fingerprint(mol_b)
    return float(DataStructs.TanimotoSimilarity(fp_a, fp_b))
