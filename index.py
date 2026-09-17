"""Vercel's supported FastAPI entrypoint; the same app is used locally."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / "backend"))
from app.main import app  # noqa: E402, F401
