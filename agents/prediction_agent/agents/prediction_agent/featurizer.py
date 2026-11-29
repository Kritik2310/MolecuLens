"""RDKit molecular featurization retained for the original predictor API."""

from rdkit import Chem
from rdkit.Chem import Descriptors, Crippen, Lipinski, rdMolDescriptors, rdFingerprintGenerator
import numpy as np

MORGAN_BITS = 2048
MORGAN_RADIUS = 2
_MORGAN_GENERATOR = rdFingerprintGenerator.GetMorganGenerator(
    radius=MORGAN_RADIUS,
    fpSize=MORGAN_BITS,
)


def mol_from_smiles(smiles: str):
    if not isinstance(smiles, str) or not smiles.strip():
        raise ValueError("SMILES must be a non-empty string.")
    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        raise ValueError(f"Invalid SMILES: {smiles}")
    return mol


def canonical_smiles(smiles: str) -> str:
    mol = mol_from_smiles(smiles)
    return Chem.MolToSmiles(mol, canonical=True)


def descriptor_vector(mol):
    return np.array([
        Descriptors.MolWt(mol),
        Crippen.MolLogP(mol),
        rdMolDescriptors.CalcTPSA(mol),
        Lipinski.NumHDonors(mol),
        Lipinski.NumHAcceptors(mol),
        Lipinski.NumRotatableBonds(mol),
    ], dtype=float)


def morgan_fingerprint(mol):
    """Return the same radius-2, 2048-bit Morgan bit vector as the legacy API."""
    return _MORGAN_GENERATOR.GetFingerprint(mol)


def morgan_vector(mol):
    fp = morgan_fingerprint(mol)
    arr = np.zeros((MORGAN_BITS,), dtype=np.float32)
    from rdkit.DataStructs import ConvertToNumpyArray
    ConvertToNumpyArray(fp, arr)
    return arr


def featurize_smiles(smiles: str):
    mol = mol_from_smiles(smiles)
    descriptors = descriptor_vector(mol)
    fingerprint = morgan_vector(mol)
    return np.concatenate([descriptors, fingerprint])


def descriptors_as_dict(smiles: str):
    mol = mol_from_smiles(smiles)
    return {
        "molecular_weight": round(float(Descriptors.MolWt(mol)), 3),
        "logp": round(float(Crippen.MolLogP(mol)), 3),
        "tpsa": round(float(rdMolDescriptors.CalcTPSA(mol)), 3),
        "hbd": int(Lipinski.NumHDonors(mol)),
        "hba": int(Lipinski.NumHAcceptors(mol)),
        "rotatable_bonds": int(Lipinski.NumRotatableBonds(mol)),
    }
