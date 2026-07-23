# SWMM `.inp` Explainer

A starter repo that turns any SWMM5 input file into a plain-English narrative — combining a **deterministic parser** with a **structured-output LLM call**.

Built as a reference implementation of the "prediction ≠ vision" design philosophy: the parser handles the 80% that is pure structured extraction, and the LLM handles only the fuzzy narrative layer, always constrained by a JSON schema.

## Architecture

```
┌──────────────┐   deterministic   ┌──────────────┐   structured JSON   ┌──────────────┐
│  .inp file   ├──────────────────▶│    Parser    ├────────────────────▶│   LLM        │
│  (any SWMM5) │                   │  (parser.py) │                     │ (explainer)  │
└──────────────┘                   └──────────────┘                     └───────┬──────┘
                                                                                │
                                                                                ▼
                                                                    ┌──────────────────┐
                                                                    │  Web UI / CLI /  │
                                                                    │  JSON API        │
                                                                    └──────────────────┘
```

- **`backend/app/parser.py`** — reads a `.inp` file into typed sections/rows. No LLM.
- **`backend/app/explainer.py`** — feeds a compact summary to OpenAI or Anthropic and receives a schema-constrained JSON explanation. Falls back to a heuristic explanation if no API key is set.
- **`backend/app/main.py`** — FastAPI server exposing `/api/explain` and `/api/parse`.
- **`backend/app/cli.py`** — `swmm-explain path/to/model.inp` for terminal use.
- **`frontend/`** — vanilla HTML/CSS/JS UI. No build step.

## Quickstart

```bash
# 1. Install
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -e ".[openai,dev]"   # or [anthropic] / [all]

# 2. Configure a provider (optional — the app runs offline in heuristic mode without a key)
export OPENAI_API_KEY=sk-...
# or: export ANTHROPIC_API_KEY=sk-ant-...

# 3. Run the web app
uvicorn app.main:app --reload --port 8000
# Open http://localhost:8000

# 4. Or use the CLI
swmm-explain ../samples/small_urban.inp
```

## Example CLI output

```
# samples/small_urban.inp

Small urban catchment with 3 subcatchments draining via 4 conduits to a single free outfall.

The model discretises 7.4 acres into three subcatchments (S1–S3) that share
a design storm rain gauge (RG1) and route to three consecutive junctions...

## Key components
  - Subcatchments: 3 — Impervious fraction 55–70%, Horton infiltration.
  - Junctions: 4 — Uniform 4 ft max depth.
  - Conduits: 4 — Circular, Manning n=0.013, 150–220 ft lengths.
  - Outfalls: 1 — FREE boundary type.

## Flagged
  [INFO] Simulation duration is only 6 hours @ [OPTIONS]
      → OK for a design storm but too short for continuous simulation.
```

## Why this repo is structured this way

Every design choice traces back to a single principle: **LLMs predict tokens; you supply the vision.**

| Layer | Who does the work | Why |
|---|---|---|
| Section extraction | Deterministic Python | Zero hallucination risk on syntax. |
| Named fields | Column schemas per section | Same reason. |
| Comments & modeler intent | Preserved verbatim | Feeds the LLM the *why*, not just the *what*. |
| Narrative & flagging | LLM with JSON schema | Prediction shines when output shape is fixed. |
| Provider choice | Env-driven | Swap OpenAI/Anthropic without code changes. |
| Offline fallback | Heuristic function | The app remains useful with no API key. |

## Extending

**Add a new SWMM section.** Add its column schema to `SECTION_SCHEMAS` in `parser.py`. That's it — the LLM prompt automatically sees the new counts.

**Add a new flag heuristic.** Two options:
1. Add it to `_heuristic_explanation` in `explainer.py` (deterministic, runs offline too).
2. Add it to the `SYSTEM_PROMPT` bullet list (LLM-authored, more nuanced).

**Swap providers.** Set `OPENAI_MODEL` or `ANTHROPIC_MODEL` in the environment.

**Add EPANET support.** Copy `parser.py` → `epanet_parser.py`, change the section schemas. The explainer layer is provider- and domain-agnostic.

## Roadmap ideas

- [ ] Diff view: upload two `.inp` files and get an LLM-authored change summary.
- [ ] Integrate PySWMM to run the model and add a *"Simulated behavior"* section.
- [ ] Retrieval over the SWMM 5.2 Reference Manual for grounded technical Q&A.
- [ ] SWMM5 → SWMM6 migration hints.
- [ ] ICM InfoWorks export prep.

## Tests

```bash
cd backend
pytest
```

## License

MIT — do whatever you want.
