"""
LLM-powered explainer for parsed SWMM .inp files.

Design philosophy (matches the "prediction != vision" principle):

1. The *parser* does deterministic extraction — high-signal, cheap, no
   hallucination risk.
2. The *LLM* is given a compact, well-structured summary and asked to
   predict a well-shaped JSON explanation. We never ask it to invent
   numeric parameters or re-parse the file.
3. Output is constrained to a JSON schema so downstream code / UI can
   render it reliably.

Provider abstraction: the module works with either OpenAI or Anthropic.
If no API key is present, it returns a *heuristic* explanation built
from parser output only — the app still runs end-to-end offline.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Any

from .parser import ParsedInp


# ---------- Output schema ---------------------------------------------------

EXPLANATION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "one_line_summary": {
            "type": "string",
            "description": "One sentence: what this model represents.",
        },
        "narrative": {
            "type": "string",
            "description": "2-4 paragraph plain-English description of the "
                           "system, drainage areas, conveyance network, and "
                           "boundary conditions.",
        },
        "key_components": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "component": {"type": "string"},
                    "count": {"type": "integer"},
                    "notes": {"type": "string"},
                },
                "required": ["component", "count", "notes"],
            },
        },
        "unusual_or_flagged": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "issue": {"type": "string"},
                    "severity": {
                        "type": "string",
                        "enum": ["info", "warning", "error"],
                    },
                    "where": {"type": "string"},
                    "why_it_matters": {"type": "string"},
                },
                "required": ["issue", "severity", "where", "why_it_matters"],
            },
        },
        "suggested_next_steps": {
            "type": "array",
            "items": {"type": "string"},
        },
    },
    "required": [
        "one_line_summary",
        "narrative",
        "key_components",
        "unusual_or_flagged",
        "suggested_next_steps",
    ],
}


SYSTEM_PROMPT = """You are a senior stormwater modeler reviewing a SWMM5 input file.

You are given a STRUCTURED SUMMARY that was produced by a deterministic
parser. Trust its numbers. Do NOT invent parameters, node names, or values
that are not in the summary. If something is not present, say so.

Your job: predict a well-formed JSON explanation that follows the given
schema exactly. Write for a fellow engineer — concrete, specific, no fluff.

Flag things that are UNUSUAL for a typical urban drainage model, for example:
- FLOW_ROUTING that is STEADY or KINWAVE when the network has loops
  (dynamic wave is usually needed).
- Very short or very long simulation durations.
- Missing INFILTRATION when SUBCATCHMENTS exist.
- Manning's n values outside 0.011-0.05 for closed conduits.
- Outfalls with unusual boundary types.
- Pollutants defined but no LANDUSES or BUILDUP.

Return ONLY JSON that conforms to the schema. No prose outside JSON."""


# ---------- Provider adapters ----------------------------------------------

@dataclass
class LLMConfig:
    provider: str = "openai"  # "openai" | "anthropic" | "none"
    model: str | None = None
    api_key: str | None = None

    @classmethod
    def from_env(cls) -> "LLMConfig":
        if os.getenv("OPENAI_API_KEY"):
            return cls(
                provider="openai",
                model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
                api_key=os.getenv("OPENAI_API_KEY"),
            )
        if os.getenv("ANTHROPIC_API_KEY"):
            return cls(
                provider="anthropic",
                model=os.getenv("ANTHROPIC_MODEL", "claude-3-5-sonnet-latest"),
                api_key=os.getenv("ANTHROPIC_API_KEY"),
            )
        return cls(provider="none")


def _build_user_prompt(parsed: ParsedInp) -> str:
    summary = parsed.summary()

    # Include first N comments from key sections — modeler intent is gold.
    def head_comments(section: str, n: int = 5) -> list[str]:
        sec = parsed.sections.get(section)
        if not sec:
            return []
        return sec.header_comments[:n]

    modeler_notes = {
        "title_section": summary["title"][:2000],
        "junction_comments": head_comments("JUNCTIONS"),
        "conduit_comments": head_comments("CONDUITS"),
        "subcatchment_comments": head_comments("SUBCATCHMENTS"),
    }

    payload = {
        "summary": summary,
        "modeler_notes": modeler_notes,
        "schema_you_must_return": EXPLANATION_SCHEMA,
    }
    return (
        "Here is the structured summary of the SWMM .inp file:\n\n"
        + json.dumps(payload, indent=2, default=str)
        + "\n\nReturn the JSON explanation now."
    )


def _call_openai(cfg: LLMConfig, user_prompt: str) -> dict[str, Any]:
    from openai import OpenAI  # type: ignore
    client = OpenAI(api_key=cfg.api_key)
    resp = client.chat.completions.create(
        model=cfg.model or "gpt-4o-mini",
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
        response_format={"type": "json_object"},
        temperature=0.2,
    )
    return json.loads(resp.choices[0].message.content or "{}")


def _call_anthropic(cfg: LLMConfig, user_prompt: str) -> dict[str, Any]:
    import anthropic  # type: ignore
    client = anthropic.Anthropic(api_key=cfg.api_key)
    resp = client.messages.create(
        model=cfg.model or "claude-3-5-sonnet-latest",
        max_tokens=2000,
        system=SYSTEM_PROMPT + "\n\nRespond with a single JSON object only.",
        messages=[{"role": "user", "content": user_prompt}],
    )
    # Anthropic returns content blocks
    text = "".join(
        block.text for block in resp.content if getattr(block, "type", "") == "text"
    )
    # Extract the first {...} JSON object
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError(f"No JSON object in Anthropic response: {text[:200]}")
    return json.loads(text[start : end + 1])


# ---------- Offline heuristic fallback -------------------------------------

def _heuristic_explanation(parsed: ParsedInp) -> dict[str, Any]:
    s = parsed.summary()
    routing = s["options"].get("FLOW_ROUTING", "unknown")
    n_sub = s["n_subcatchments"]
    n_j = s["n_junctions"]
    n_c = s["n_conduits"]

    flags = []
    if n_sub > 0 and "INFILTRATION" not in s["section_counts"]:
        flags.append({
            "issue": "Subcatchments defined but no INFILTRATION section",
            "severity": "warning",
            "where": "[INFILTRATION]",
            "why_it_matters": "Without infiltration, runoff volumes will be "
                              "overestimated for pervious areas.",
        })
    if routing.upper() in {"STEADY", "KINWAVE"} and n_c > 20:
        flags.append({
            "issue": f"FLOW_ROUTING={routing} on a network with {n_c} conduits",
            "severity": "warning",
            "where": "[OPTIONS]",
            "why_it_matters": "Larger looped networks usually need DYNWAVE "
                              "for accurate hydraulics.",
        })

    return {
        "one_line_summary": (
            f"SWMM model with {n_sub} subcatchments, {n_j} junctions, "
            f"and {n_c} conduits (flow routing: {routing})."
        ),
        "narrative": (
            "Heuristic explanation (no LLM key configured). "
            f"The model contains {n_sub} subcatchment(s) draining into a "
            f"network of {n_j} junction(s) connected by {n_c} conduit(s). "
            f"Flow routing is set to {routing}. "
            "Set OPENAI_API_KEY or ANTHROPIC_API_KEY to get a full narrative."
        ),
        "key_components": [
            {"component": "Subcatchments", "count": n_sub, "notes": "Runoff-generating areas."},
            {"component": "Junctions", "count": n_j, "notes": "Network nodes."},
            {"component": "Conduits", "count": n_c, "notes": "Pipes / channels."},
            {"component": "Outfalls", "count": s["n_outfalls"], "notes": "Downstream boundaries."},
            {"component": "Storage units", "count": s["n_storage"], "notes": "Ponds, tanks, basins."},
            {"component": "Pumps", "count": s["n_pumps"], "notes": ""},
            {"component": "Weirs", "count": s["n_weirs"], "notes": ""},
            {"component": "Orifices", "count": s["n_orifices"], "notes": ""},
        ],
        "unusual_or_flagged": flags,
        "suggested_next_steps": [
            "Configure an LLM API key for a full narrative explanation.",
            "Run the model and compare continuity errors.",
            "Verify all outfalls have appropriate boundary conditions.",
        ],
    }


# ---------- Public API ------------------------------------------------------

def explain(parsed: ParsedInp, config: LLMConfig | None = None) -> dict[str, Any]:
    """Return a structured explanation of the parsed .inp file."""
    cfg = config or LLMConfig.from_env()

    if cfg.provider == "none":
        return _heuristic_explanation(parsed)

    user_prompt = _build_user_prompt(parsed)
    try:
        if cfg.provider == "openai":
            return _call_openai(cfg, user_prompt)
        if cfg.provider == "anthropic":
            return _call_anthropic(cfg, user_prompt)
    except Exception as e:  # noqa: BLE001
        fallback = _heuristic_explanation(parsed)
        fallback["unusual_or_flagged"].append({
            "issue": f"LLM call failed: {type(e).__name__}",
            "severity": "info",
            "where": "explainer",
            "why_it_matters": f"Falling back to heuristic. Detail: {e}",
        })
        return fallback

    return _heuristic_explanation(parsed)
