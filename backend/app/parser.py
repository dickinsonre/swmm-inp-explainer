"""
SWMM5 .inp file parser.

The parser is intentionally *dumb and deterministic* — it does not try to
interpret hydraulic meaning. That job belongs to the LLM explainer, which
receives the structured output of this parser as context.

Design notes:
- SWMM .inp files are section-based, with `[SECTION]` headers.
- Comments start with `;` and are preserved so the LLM can see the modeler's
  intent (very valuable signal).
- Whitespace-delimited columns per section. The column schemas below cover
  the most common sections; unknown sections are captured verbatim so
  nothing is silently dropped.

References:
- EPA SWMM 5.2 User Manual, Appendix D (Input File Format).
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any


# ---------- Section column schemas -----------------------------------------
# Each entry: canonical column names for the *first N* whitespace-delimited
# fields on a line. Extra fields are captured as `extras`. This is enough
# structure for an LLM to reason well, without over-fitting to every SWMM
# quirk.
SECTION_SCHEMAS: dict[str, list[str]] = {
    "TITLE": [],  # free text
    "OPTIONS": ["option", "value"],
    "EVAPORATION": ["type", "value"],
    "RAINGAGES": ["name", "format", "interval", "scf", "source_type", "source_name"],
    "SUBCATCHMENTS": [
        "name", "raingage", "outlet", "area", "pct_imperv",
        "width", "slope", "curb_length",
    ],
    "SUBAREAS": [
        "subcatchment", "n_imperv", "n_perv", "s_imperv", "s_perv",
        "pct_zero", "route_to",
    ],
    "INFILTRATION": ["subcatchment", "p1", "p2", "p3", "p4", "p5"],
    "JUNCTIONS": ["name", "elevation", "max_depth", "init_depth", "sur_depth", "aponded"],
    "OUTFALLS": ["name", "elevation", "type", "stage_data", "gated"],
    "STORAGE": ["name", "elevation", "max_depth", "init_depth", "shape", "curve_name_or_params"],
    "CONDUITS": [
        "name", "from_node", "to_node", "length", "roughness",
        "in_offset", "out_offset", "init_flow", "max_flow",
    ],
    "PUMPS": ["name", "from_node", "to_node", "pump_curve", "status", "startup", "shutoff"],
    "ORIFICES": ["name", "from_node", "to_node", "type", "offset", "cd", "flap", "orate"],
    "WEIRS": [
        "name", "from_node", "to_node", "type", "crest_height",
        "cd", "gated", "ec", "cd2", "surcharge",
    ],
    "XSECTIONS": [
        "link", "shape", "geom1", "geom2", "geom3", "geom4", "barrels",
    ],
    "LOSSES": ["conduit", "kentry", "kexit", "kavg", "flap", "seepage"],
    "POLLUTANTS": [
        "name", "units", "crain", "cgw", "crdii", "kdecay",
        "snow_only", "co_pollutant", "co_fraction", "cdwf", "cinit",
    ],
    "LANDUSES": ["name", "sweep_interval", "availability", "last_swept"],
    "TIMESERIES": ["name", "date_or_time", "value"],
    "REPORT": ["option", "value"],
    "TAGS": ["object_type", "name", "tag"],
    "COORDINATES": ["node", "x", "y"],
    "VERTICES": ["link", "x", "y"],
    "SYMBOLS": ["gage", "x", "y"],
    "POLYGONS": ["subcatchment", "x", "y"],
}


@dataclass
class ParsedLine:
    """One data row inside a section, with named fields + extras + comment."""
    fields: dict[str, str]
    extras: list[str] = field(default_factory=list)
    comment: str | None = None
    raw: str = ""


@dataclass
class ParsedSection:
    """A single [SECTION] block."""
    name: str
    lines: list[ParsedLine] = field(default_factory=list)
    # Comments that appeared inside the section but not attached to a data row
    header_comments: list[str] = field(default_factory=list)
    # For unknown/free-form sections (e.g. TITLE), preserve raw text.
    raw_text: str = ""


@dataclass
class ParsedInp:
    """The full parsed .inp file."""
    sections: dict[str, ParsedSection] = field(default_factory=dict)
    source_filename: str | None = None

    def summary(self) -> dict[str, Any]:
        """Compact, LLM-friendly summary — small enough to fit in a prompt."""
        counts = {name: len(sec.lines) for name, sec in self.sections.items()}

        options = {}
        opt = self.sections.get("OPTIONS")
        if opt:
            for ln in opt.lines:
                k = ln.fields.get("option")
                v = ln.fields.get("value")
                if k:
                    options[k] = v

        title = ""
        t = self.sections.get("TITLE")
        if t:
            title = t.raw_text.strip()

        return {
            "title": title,
            "section_counts": counts,
            "options": options,
            "n_subcatchments": counts.get("SUBCATCHMENTS", 0),
            "n_junctions": counts.get("JUNCTIONS", 0),
            "n_outfalls": counts.get("OUTFALLS", 0),
            "n_storage": counts.get("STORAGE", 0),
            "n_conduits": counts.get("CONDUITS", 0),
            "n_pumps": counts.get("PUMPS", 0),
            "n_weirs": counts.get("WEIRS", 0),
            "n_orifices": counts.get("ORIFICES", 0),
            "pollutants": [
                ln.fields.get("name") for ln in
                self.sections.get("POLLUTANTS", ParsedSection("POLLUTANTS")).lines
            ],
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_filename": self.source_filename,
            "sections": {
                name: {
                    "name": sec.name,
                    "header_comments": sec.header_comments,
                    "raw_text": sec.raw_text if not sec.lines else "",
                    "lines": [asdict(ln) for ln in sec.lines],
                }
                for name, sec in self.sections.items()
            },
            "summary": self.summary(),
        }


# ---------- Parser ----------------------------------------------------------

def parse_inp(text: str, filename: str | None = None) -> ParsedInp:
    """Parse a SWMM5 .inp file into a ParsedInp structure.

    Robustness rules:
    - Blank lines are skipped.
    - Lines starting with `;;` are treated as column-header comments and
      dropped.
    - Lines starting with `;` (single semicolon) attach as header_comments
      to the current section — these often contain the modeler's notes.
    - Unknown sections are still captured (raw_text) so nothing is lost.
    """
    parsed = ParsedInp(source_filename=filename)
    current: ParsedSection | None = None
    raw_buffer: list[str] = []

    def flush_raw():
        if current is not None and raw_buffer:
            current.raw_text = "\n".join(raw_buffer).strip()

    for raw_line in text.splitlines():
        line = raw_line.rstrip()

        # Section header
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            flush_raw()
            raw_buffer = []
            section_name = stripped[1:-1].strip().upper()
            current = ParsedSection(name=section_name)
            parsed.sections[section_name] = current
            continue

        if current is None:
            # Preamble before any section header — ignore.
            continue

        # Comment-only lines
        if stripped.startswith(";;"):
            # Column headers — skip.
            continue
        if stripped.startswith(";"):
            current.header_comments.append(stripped.lstrip(";").strip())
            raw_buffer.append(line)
            continue

        if not stripped:
            raw_buffer.append(line)
            continue

        raw_buffer.append(line)

        # Free-form sections (TITLE) — just accumulate raw_text
        if current.name == "TITLE":
            continue

        # Split inline comment off (SWMM allows trailing `;comment`)
        comment: str | None = None
        data_part = line
        if ";" in line:
            data_part, _, comment = line.partition(";")
            comment = comment.strip() or None

        tokens = data_part.split()
        if not tokens:
            continue

        schema = SECTION_SCHEMAS.get(current.name, [])
        fields: dict[str, str] = {}
        for i, col in enumerate(schema):
            if i < len(tokens):
                fields[col] = tokens[i]
        extras = tokens[len(schema):] if schema else tokens

        current.lines.append(ParsedLine(
            fields=fields,
            extras=extras,
            comment=comment,
            raw=line,
        ))

    flush_raw()
    return parsed


def parse_inp_file(path: str) -> ParsedInp:
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        return parse_inp(f.read(), filename=path)
