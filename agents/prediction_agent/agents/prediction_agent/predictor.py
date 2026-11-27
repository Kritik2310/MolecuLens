from pathlib import Path
import pandas as pd
import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import train_test_split
from sklearn.metrics import accuracy_score, precision_score, recall_score, f1_score, roc_auc_score

from .featurizer import featurize_smiles

class TargetPredictor:
    """
    Target-specific binary activity predictor.

    Expected training CSV columns:
      smiles,target,activity_label

    activity_label:
      0 = inactive
      1 = active

    NOTE:
    The repository sample data are DEMO/TOY labels only.
    Replace them with consistently processed ChEMBL data before making
    scientific claims.
    """

    def __init__(self, target: str, training_csv: str, random_state: int = 42):
        self.target = target
        self.training_csv = Path(training_csv)
        self.random_state = random_state
        self.model = None
        self.metrics = {}

    def _load_data(self):
        df = pd.read_csv(self.training_csv)
        required = {"smiles", "target", "activity_label"}
        missing = required - set(df.columns)
        if missing:
            raise ValueError(f"Training data missing columns: {sorted(missing)}")

        df = df[df["target"].astype(str).str.upper() == self.target.upper()].copy()
        if len(df) < 10:
            raise ValueError(
                f"Need at least 10 training rows for demo model; got {len(df)} for {self.target}."
            )

        X, y = [], []
        valid_rows = []
        for _, row in df.iterrows():
            try:
                X.append(featurize_smiles(row["smiles"]))
                y.append(int(row["activity_label"]))
                valid_rows.append(row)
            except ValueError:
                continue

        if len(set(y)) < 2:
            raise ValueError(f"Training data for {self.target} must contain both classes.")

        return np.asarray(X), np.asarray(y)

    def train(self):
        X, y = self._load_data()

        X_train, X_test, y_train, y_test = train_test_split(
            X, y, test_size=0.25, random_state=self.random_state, stratify=y
        )

        self.model = RandomForestClassifier(
            n_estimators=200,
            random_state=self.random_state,
            class_weight="balanced"
        )
        self.model.fit(X_train, y_train)

        pred = self.model.predict(X_test)
        prob = self.model.predict_proba(X_test)[:, 1]

        self.metrics = {
            "accuracy": round(float(accuracy_score(y_test, pred)), 4),
            "precision": round(float(precision_score(y_test, pred, zero_division=0)), 4),
            "recall": round(float(recall_score(y_test, pred, zero_division=0)), 4),
            "f1": round(float(f1_score(y_test, pred, zero_division=0)), 4),
            "roc_auc": round(float(roc_auc_score(y_test, prob)), 4)
        }
        return self

    def predict(self, smiles: str):
        if self.model is None:
            self.train()

        X = featurize_smiles(smiles).reshape(1, -1)
        probability = float(self.model.predict_proba(X)[0, 1])
        label = "active" if probability >= 0.5 else "inactive"

        return {
            "label": label,
            "score": round(probability, 4)
        }
