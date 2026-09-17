"""Semantic reference retrieval from an immutable, privately prepared bundle."""
from functools import lru_cache
from pathlib import Path

from ..config import get_settings
from .embedding import MiniLMEncoder
from .store import ReferenceStore


@lru_cache(maxsize=1)
def get_encoder(model_dir: str) -> MiniLMEncoder:
    return MiniLMEncoder(Path(model_dir))


@lru_cache(maxsize=1)
def get_store(bundle_path: str) -> ReferenceStore:
    return ReferenceStore.load(Path(bundle_path))


def initialize_retrieval() -> None:
    settings = get_settings()
    get_store(str(settings.reference_bundle))
    get_encoder(str(settings.model_dir)).encode(["Meeting minutes"])


def search_similar_chunks(query_text: str, bundle_path: str, top_k: int = 5,
                          section_type: str | None = None) -> list[dict]:
    encoder = get_encoder(str(get_settings().model_dir))
    return get_store(bundle_path).search(encoder.encode([query_text])[0], top_k, section_type)
