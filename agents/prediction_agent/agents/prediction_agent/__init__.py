"""MolecuLens Prediction Agent package.

Lazy import avoids runpy's duplicate-module warning when executing
``python -m agents.prediction_agent.agent`` while preserving the package-level
``from agents.prediction_agent import PredictionAgent`` import.
"""

__all__ = ["PredictionAgent"]


def __getattr__(name):
    if name == "PredictionAgent":
        from .agent import PredictionAgent

        return PredictionAgent
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
