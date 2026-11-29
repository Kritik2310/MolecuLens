from rdkit import Chem
from rdkit.Chem import Descriptors, Crippen, Lipinski, rdMolDescriptors, AllChem
import numpy as np

MORGAN_BITS = 2048
MORGAN_RADIUS = 2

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

def morgan_vector(mol):
    fp = AllChem.GetMorganFingerprintAsBitVect(
        mol, radius=MORGAN_RADIUS, nBits=MORGAN_BITS
    )
    arr = np.zeros((MORGAN_BITS,), dtype=np.float32)
    # RDKit fills the numpy array in-place.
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
        "rotatable_bonds": int(Lipinski.NumRotatableBonds(mol))
    }
