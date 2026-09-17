"""Create a source-only release without the original confidential Git history."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil

ROOT = Path(__file__).resolve().parents[1]
# Values that must never reach a published file. .env.example ships with the
# release, so a filled-in template is itself a leak.
SENSITIVE_KEYS = ("MEMBER_PASSWORD", "OPENAI_API_KEY", "REFERENCE_BUNDLE_TOKEN",
                  "REFERENCE_BUNDLE_SHA256", "REFERENCE_BUNDLE_URL")
ROOT_FILES = (".gitignore", ".dockerignore", ".vercelignore", ".python-version", ".env.example", "Dockerfile", "start.sh",
              "index.py", "requirements.txt", "vercel.json", "README.md", "README_hf.md")
SCRIPT_FILES = ("prepare_model.py", "run_ingest.py", "run_review.py", "verify_retrieval.py", "check_local_documents.py", "check_provider.py", "export_public_source.py")
DOC_FILES = ("deployment.md", "privacy.md", "verification.md", "phase-status.md")


def sources(root=ROOT):
    files = [root / name for name in ROOT_FILES]
    files += [root / "scripts" / name for name in SCRIPT_FILES]
    files += [root / "docs" / name for name in DOC_FILES]
    files += [root / "docs/images" / name for name in ("access.png", "demo-result.png")]
    files += list((root / "backend/app").rglob("*.py"))
    files += [root / "backend/requirements.txt", root / "backend/requirements-ingest.txt"]
    files += [root / "frontend" / name for name in ("index.html", "app.js", "demo.js", "styles.css")]
    files += list((root / "tests").glob("test_*.py")) + [root / "tests/browser_smoke.cjs"]
    for file in files:
        if not file.is_file() or file.is_symlink() or not file.resolve().is_relative_to(root.resolve()):
            raise ValueError("Release input missing or outside the source root")
    return sorted(set(files))


def _assignments(path):
    values = {}
    if not path.is_file():
        return values
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            key, _, value = stripped.partition("=")
            if value.strip():
                values[key.strip()] = value.strip()
    return values


def _private_identifiers(url):
    """Owner, repository, and pinned commit implied by a private bundle URL."""
    found = set()
    repository = re.search(r"/repos/([^/]+)/([^/]+)/contents/", url)
    if repository:
        found.update(repository.groups())
    commit = re.search(r"[?&]ref=([0-9a-f]{40})", url)
    if commit:
        found.add(commit.group(1))
    return {value for value in found if len(value) >= 6}


def refuse_secret_leaks(files, root=ROOT):
    """Fail before writing anything if the release would publish real secrets.

    Compares every release input against the local .env and rejects a
    filled-in .env.example. Messages name the file and variable only; no secret
    value is ever printed. A public clone without .env simply has less to check.
    """
    problems = []
    for key, value in _assignments(root / ".env.example").items():
        if key in SENSITIVE_KEYS:
            problems.append(f".env.example assigns {key}; that template is published")
    secrets = {key: value for key, value in _assignments(root / ".env").items()
               if key in SENSITIVE_KEYS and len(value) >= 8}
    identifiers = _private_identifiers(secrets.get("REFERENCE_BUNDLE_URL", ""))
    for file in files:
        try:
            text = file.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        name = file.relative_to(root).as_posix() if file.is_relative_to(root) else file.name
        for key, value in secrets.items():
            if value in text:
                problems.append(f"{name} contains the real {key}")
        if any(identifier in text for identifier in identifiers):
            problems.append(f"{name} contains a private repository or commit identifier")
    if problems:
        raise SystemExit("Refusing to export; a published file would leak private data:\n  - "
                         + "\n  - ".join(sorted(set(problems))))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "output/public-release-vercel")
    args = parser.parse_args()
    destination = args.output.resolve()
    if destination.exists():
        raise SystemExit("Choose a new empty destination; existing releases are never overwritten.")
    inputs = sources()
    refuse_secret_leaks(inputs)
    destination.mkdir(parents=True)
    manifest = {}
    for source in inputs:
        relative = source.relative_to(ROOT)
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        manifest[relative.as_posix()] = hashlib.sha256(target.read_bytes()).hexdigest()
    (destination / "release-manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Exported {len(inputs)} source files plus checksums. No .git history, PDFs, bundles, logs, or secrets were copied.")
    print("Publish this reviewed directory to a NEW repository. Keep the original repository private.")


if __name__ == "__main__":
    main()
