"""Download only the pinned PUBLIC model assets, never private references."""
import argparse
import hashlib
import os
from pathlib import Path
import sys
import tempfile
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.rag.model_spec import MODEL_ID, MODEL_REVISION, MODEL_SHA256, TOKENIZER_SHA256


def prepare_model(destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    for remote, name, expected in [("onnx/model.onnx", "model.onnx", MODEL_SHA256),
                                   ("tokenizer.json", "tokenizer.json", TOKENIZER_SHA256)]:
        target = destination / name
        if target.is_file():
            with target.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() == expected:
                    continue
        temporary = None
        try:
            digest = hashlib.sha256()
            size = 0
            url = f"https://huggingface.co/{MODEL_ID}/resolve/{MODEL_REVISION}/{remote}"
            with urlopen(url, timeout=120) as response:
                with tempfile.NamedTemporaryFile(dir=destination, delete=False) as stream:
                    temporary = Path(stream.name)
                    while block := response.read(1024 * 1024):
                        size += len(block)
                        if size > 100 * 1024 * 1024:
                            raise RuntimeError("Model artifact exceeds size limit")
                        stream.write(block)
                        digest.update(block)
            if digest.hexdigest() != expected:
                raise RuntimeError("Public model checksum mismatch")
            os.replace(temporary, target)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "data/models/all-MiniLM-L6-v2")
    args = parser.parse_args()
    try:
        prepare_model(args.output)
    except Exception:
        raise SystemExit("Public model preparation failed; check network access and retry.") from None
    print("Pinned public embedding model is ready.")
