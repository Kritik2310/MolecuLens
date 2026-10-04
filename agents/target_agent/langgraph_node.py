"""Adapter so the Target Agent can be dropped into the MolecuLens LangGraph pipeline later.

Usage:  graph.add_node("target_agent", target_agent_node)
It reads state["spec"] (disease, target_name, target_ids) and writes state["target_profile"].
No langgraph import is needed here: a node is just a function taking and returning dicts.
"""
from __future__ import annotations

from .pipeline import run_target_agent


def target_agent_node(state: dict) -> dict:
    spec = state.get("spec") or {}
    ids = spec.get("target_ids") or {}
    report = run_target_agent(
        objective=state.get("user_query") or spec.get("objective"),
        target=spec.get("target_name"),
        gene=ids.get("gene") or ids.get("gene_symbol"),
        disease=spec.get("disease"),
        run_id=state.get("run_id"),
    )
    return {
        "target_profile": report,
        "trace": [{"node": "target_agent", "event": "done", "status": report["status"]}],
    }
