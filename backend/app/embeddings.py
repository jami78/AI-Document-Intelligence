"""Optional semantic embeddings. Stored in JSON for a zero-infrastructure demo.
For production-scale search, move this vector column to pgvector or a vector DB.
"""
from __future__ import annotations
import math

from .config import OPENAI_API_KEY, OPENAI_BASE_URL


def embed_text(text: str) -> list[float] | None:
    if not OPENAI_API_KEY:
        return None
    import httpx
    response = httpx.post(
        f"{OPENAI_BASE_URL.rstrip('/')}/embeddings",
        headers={"Authorization": f"Bearer {OPENAI_API_KEY}"},
        json={"model": "text-embedding-3-small", "input": text[:12000]},
        timeout=60.0,
    )
    response.raise_for_status()
    return response.json()["data"][0]["embedding"]


def cosine_similarity(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    return dot / (norm_a * norm_b) if norm_a and norm_b else 0.0
