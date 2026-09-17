"""Server-side configuration shared by the API, worker, and local scripts."""
import os
import tempfile
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _text(name: str, default: str) -> str:
    """Treat an unset, empty, or whitespace-only variable as unconfigured.

    Hosting dashboards routinely hold a variable with a blank value. That must
    behave exactly like not setting it, not like an invalid setting.
    """
    return (os.environ.get(name) or "").strip() or default


def _path(name: str, default: str) -> Path:
    value = Path(_text(name, default)).expanduser()
    return value if value.is_absolute() else PROJECT_ROOT / value


def _hosted() -> bool:
    """True when Vercel's system environment variables are visible.

    Those variables are opt-in per project ("Enable access to System
    Environment Variables"), so this is only a convenience signal. A deployment
    sets APP_RUNTIME=vercel and APP_ENV=production explicitly rather than
    depending on it being enabled.
    """
    for name in ("VERCEL", "VERCEL_ENV", "VERCEL_URL", "VERCEL_DEPLOYMENT_ID"):
        value = (os.environ.get(name) or "").strip().lower()
        if value and value not in {"0", "false"}:
            return True
    return False


@dataclass(frozen=True)
class Settings:
    reference_bundle: Path
    model_dir: Path
    reference_url: str = field(default="", repr=False)
    reference_token: str = field(default="", repr=False)
    reference_sha256: str = ""
    api_key: str = field(default="", repr=False)
    llm_base_url: str | None = None
    llm_model: str = "gpt-4o-mini"
    llm_timeout_seconds: float = 90.0
    max_upload_bytes: int = 10 * 1024 * 1024
    frontend_origins: tuple[str, ...] = ()
    member_password: str = field(default="", repr=False)
    production: bool = False
    serverless: bool = False


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    load_dotenv(PROJECT_ROOT / ".env", override=False)
    runtime = _text("APP_RUNTIME", "local").lower()
    if runtime not in {"local", "vercel"}:
        raise ValueError("APP_RUNTIME must be local or vercel")
    serverless = _hosted() or runtime == "vercel"
    timeout = float(_text("LLM_TIMEOUT_SECONDS", "90"))
    upload_mb = int(_text("MAX_UPLOAD_MB", "4" if serverless else "10"))
    if not 1 <= upload_mb <= 25 or not 1 <= timeout <= 300:
        raise ValueError("Invalid review resource limits")
    origins = tuple(v.strip() for v in os.environ.get("FRONTEND_ORIGIN", "").split(",") if v.strip())
    if "*" in origins:
        raise ValueError("FRONTEND_ORIGIN must contain explicit origins")
    environment = _text("APP_ENV", "development").lower()
    if environment not in {"development", "production"}:
        raise ValueError("APP_ENV must be development or production")
    production = environment == "production" or _hosted()
    password = os.environ.get("MEMBER_PASSWORD", "")
    if password and len(password) < 12:
        raise ValueError("MEMBER_PASSWORD must contain at least 12 characters")
    base_url = os.environ.get("LLM_BASE_URL") or None
    if production and base_url and urlparse(base_url).scheme != "https":
        raise ValueError("The production LLM endpoint must use HTTPS")
    # Vercel's application directory is read-only. Never bake private bundles
    # into functions; cache the authenticated runtime download in scratch space.
    reference_bundle = (Path(tempfile.gettempdir()) / "mom-reviewer/reference.zip" if serverless
                        else _path("REFERENCE_BUNDLE_PATH", "data/reference/reference.zip"))
    return Settings(
        reference_bundle=reference_bundle,
        model_dir=_path("EMBEDDING_MODEL_DIR", "model_assets" if serverless else "data/models/all-MiniLM-L6-v2"),
        reference_url=os.environ.get("REFERENCE_BUNDLE_URL", ""),
        reference_token=os.environ.get("REFERENCE_BUNDLE_TOKEN", ""),
        reference_sha256=os.environ.get("REFERENCE_BUNDLE_SHA256", ""),
        api_key=os.environ.get("OPENAI_API_KEY", ""),
        llm_base_url=base_url,
        llm_model=_text("LLM_MODEL", "gpt-4o-mini"),
        llm_timeout_seconds=timeout,
        max_upload_bytes=min(upload_mb, 4 if serverless else 25) * 1024 * 1024,
        frontend_origins=origins,
        member_password=password,
        production=production,
        serverless=serverless,
    )
