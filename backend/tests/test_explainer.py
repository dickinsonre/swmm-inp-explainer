"""Tests for the LLM-optional explainer (offline heuristic path)."""
from pathlib import Path

from app.explainer import LLMConfig, explain
from app.parser import parse_inp_file

SAMPLE = Path(__file__).resolve().parent.parent.parent / "samples" / "small_urban.inp"


def test_heuristic_explanation_shape():
    parsed = parse_inp_file(str(SAMPLE))
    result = explain(parsed, config=LLMConfig(provider="none"))
    assert "one_line_summary" in result
    assert "narrative" in result
    assert isinstance(result["key_components"], list)
    assert isinstance(result["unusual_or_flagged"], list)
    assert isinstance(result["suggested_next_steps"], list)


def test_heuristic_reports_correct_counts():
    parsed = parse_inp_file(str(SAMPLE))
    result = explain(parsed, config=LLMConfig(provider="none"))
    comps = {c["component"]: c["count"] for c in result["key_components"]}
    assert comps["Subcatchments"] == 3
    assert comps["Conduits"] == 4
