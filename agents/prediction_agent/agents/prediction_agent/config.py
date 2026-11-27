TARGET_CONFIG = {
    "BACE1": {
        "disease": "Alzheimer's Disease",
        "model_name": "RandomForestClassifier",
        "model_version": "demo-0.1"
    },
    "DPP4": {
        "disease": "Type 2 Diabetes",
        "model_name": "RandomForestClassifier",
        "model_version": "demo-0.1"
    }
}

SUPPORTED_TARGETS = set(TARGET_CONFIG.keys())

FEATURE_NAMES = [
    "molecular_weight",
    "logp",
    "tpsa",
    "hbd",
    "hba",
    "rotatable_bonds",
    "morgan_bit_0_to_2047"
]
