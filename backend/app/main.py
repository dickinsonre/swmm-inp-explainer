"""FastAPI server for the SWMM .inp Explainer."""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .explainer import LLMConfig, explain
from .parser import parse_inp

app = FastAPI(
    title="SWMM .inp Explainer",
    version="0.1.0",
    description="Upload a SWMM5 .inp file and get a plain-English explanation.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

MAX_BYTES = 10 * 1024 * 1024  # 10 MB


@app.get("/api/health")
def health() -> dict[str, str]:
    cfg = LLMConfig.from_env()
    return {"status": "ok", "llm_provider": cfg.provider}


@app.post("/api/explain")
async def explain_endpoint(file: UploadFile = File(...)) -> dict:
    raw = await file.read()
    if len(raw) > MAX_BYTES:
        raise HTTPException(413, f"File exceeds {MAX_BYTES} bytes")
    try:
        text = raw.decode("utf-8", errors="replace")
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, f"Could not decode file: {e}") from e

    parsed = parse_inp(text, filename=file.filename)
    explanation = explain(parsed)

    return {
        "filename": file.filename,
        "summary": parsed.summary(),
        "explanation": explanation,
    }


@app.post("/api/parse")
async def parse_endpoint(file: UploadFile = File(...)) -> dict:
    """Parser-only endpoint — deterministic, no LLM call."""
    raw = await file.read()
    text = raw.decode("utf-8", errors="replace")
    parsed = parse_inp(text, filename=file.filename)
    return parsed.to_dict()


# ---------- Static frontend -------------------------------------------------
FRONTEND_DIR = Path(__file__).resolve().parent.parent.parent / "frontend"

if FRONTEND_DIR.exists():
    app.mount(
        "/static",
        StaticFiles(directory=str(FRONTEND_DIR)),
        name="static",
    )

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(str(FRONTEND_DIR / "index.html"))
