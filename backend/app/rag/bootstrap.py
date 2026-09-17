"""Download a private reference bundle at runtime, never during image builds."""
import hashlib
import hmac
import os
import re
import tempfile
from pathlib import Path
from urllib.parse import urlparse

import httpx

from ..config import Settings
from .model_spec import MAX_BUNDLE_BYTES


def ensure_reference_bundle(settings: Settings) -> bool:
    path = settings.reference_bundle
    expected = settings.reference_sha256.lower()
    if expected and not re.fullmatch(r"[a-f0-9]{64}", expected):
        raise RuntimeError("Reference checksum configuration is invalid")
    if path.is_file():
        if not expected:
            if settings.reference_url:
                raise RuntimeError("Remote reference bundles require a checksum")
            return True
        with path.open("rb") as stream:
            actual = hashlib.file_digest(stream, "sha256").hexdigest()
        if hmac.compare_digest(actual, expected):
            return True
    if not settings.reference_url:
        if path.exists():
            raise RuntimeError("Reference bundle integrity check failed")
        return False
    url = urlparse(settings.reference_url)
    if (url.scheme != "https" or url.hostname != "api.github.com"
            or url.port not in (None, 443) or url.username or url.password or url.fragment
            or not re.fullmatch(r"/repos/[^/]+/[^/]+/contents/.+", url.path)
            or not expected or not settings.reference_token):
        raise RuntimeError("Private reference download configuration is invalid")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        # Never redirect credentials to another endpoint.
        with httpx.stream("GET", settings.reference_url, timeout=60, follow_redirects=False,
                          headers={"Authorization": f"Bearer {settings.reference_token}",
                                   "Accept": "application/vnd.github.raw+json",
                                   "X-GitHub-Api-Version": "2022-11-28"}) as response:
            response.raise_for_status()
            digest = hashlib.sha256()
            count = 0
            with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False) as stream:
                temporary = Path(stream.name)
                for block in response.iter_bytes(64 * 1024):
                    count += len(block)
                    if count > MAX_BUNDLE_BYTES:
                        raise ValueError()
                    digest.update(block)
                    stream.write(block)
            if not hmac.compare_digest(digest.hexdigest(), expected):
                raise ValueError()
        os.replace(temporary, path)
        return True
    except Exception:
        raise RuntimeError("Private reference download failed") from None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
