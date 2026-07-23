"""Tests for the deterministic parser layer."""
from pathlib import Path

from app.parser import parse_inp, parse_inp_file

SAMPLE = Path(__file__).resolve().parent.parent.parent / "samples" / "small_urban.inp"


def test_parses_sample_file():
    parsed = parse_inp_file(str(SAMPLE))
    s = parsed.summary()
    assert s["n_subcatchments"] == 3
    assert s["n_junctions"] == 4
    assert s["n_outfalls"] == 1
    assert s["n_conduits"] == 4
    assert s["options"]["FLOW_ROUTING"] == "DYNWAVE"
    assert s["options"]["FLOW_UNITS"] == "CFS"


def test_named_fields_extracted():
    parsed = parse_inp_file(str(SAMPLE))
    conduits = parsed.sections["CONDUITS"].lines
    assert conduits[0].fields["name"] == "C1"
    assert conduits[0].fields["from_node"] == "J1"
    assert conduits[0].fields["to_node"] == "J2"
    assert conduits[0].fields["length"] == "200"


def test_unknown_section_preserved():
    inp = """[TITLE]
Custom model

[MY_CUSTOM_SECTION]
foo bar baz
"""
    parsed = parse_inp(inp)
    assert "MY_CUSTOM_SECTION" in parsed.sections
    # Even without a schema, tokens go into extras.
    assert parsed.sections["MY_CUSTOM_SECTION"].lines[0].extras == ["foo", "bar", "baz"]


def test_inline_comment_captured():
    inp = """[JUNCTIONS]
J1 100 5 0 0 0 ; this is a manhole
"""
    parsed = parse_inp(inp)
    ln = parsed.sections["JUNCTIONS"].lines[0]
    assert ln.fields["name"] == "J1"
    assert ln.comment == "this is a manhole"
