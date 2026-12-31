"""Optional semantic prompt similarity; lexical scoring remains the core fallback.

No model is downloaded automatically. Callers must explicitly provide a model
name and opt into the heavier sentence-transformers backend.
"""
from __future__ import annotations

from functools import lru_cache
from typing import Any

try:  # Optional, large dependency
    from sentence_transformers import SentenceTransformer  # type: ignore
except ImportError:  # pragma: no cover - host dependent
    SentenceTransformer = None


def semantic_backend_available() -> bool:
    return SentenceTransformer is not None


@lru_cache(maxsize=2)
def _load_model(model_name: str) -> Any:
    if SentenceTransformer is None:
        raise RuntimeError("sentence-transformers is not installed; use ClipForge's lexical prompt scoring")
    return SentenceTransformer(model_name, local_files_only=True)


def semantic_similarity(prompt: str, text: str, *, model_name: str | None = None) -> float | None:
    """Return cosine similarity when explicitly configured, else None.

    Returning None is intentional: callers should retain the existing Unicode
    lexical overlap score instead of silently downloading or loading a model.
    """
    if not model_name or SentenceTransformer is None or not prompt.strip() or not text.strip():
        return None
    model = _load_model(model_name)
    vectors = model.encode([prompt, text], normalize_embeddings=True)
    try:
        return float(vectors[0] @ vectors[1])
    except (TypeError, AttributeError):
        return float(sum(float(a) * float(b) for a, b in zip(vectors[0], vectors[1])))
