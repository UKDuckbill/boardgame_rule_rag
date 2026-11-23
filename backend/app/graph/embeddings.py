import hashlib
import math
import re
from abc import ABC, abstractmethod

_WORD_RE = re.compile(r"[0-9A-Za-z가-힣]+")


class EmbeddingProvider(ABC):
    """Abstract text embedding interface producing fixed-dimension L2 vectors."""

    dim: int = 1536

    @abstractmethod
    def embed(self, text: str) -> list[float]:
        """Encode input text into a normalized embedding vector."""


class LocalFeatureEmbedder(EmbeddingProvider):
    """Deterministic key-free hybrid word + char n-gram feature-hashing embedder."""

    def __init__(self, dim: int = 1536) -> None:
        self.dim = dim

    def embed(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        cleaned = " ".join(text.strip().lower().split())
        if not cleaned:
            return vec

        tokens = _WORD_RE.findall(cleaned)
        for tok in tokens:
            self._accumulate(vec, f"w:{tok}", weight=2.0)
            if len(tok) >= 2:
                for n in (2, 3):
                    if len(tok) >= n:
                        for idx in range(len(tok) - n + 1):
                            self._accumulate(vec, f"c{n}:{tok[idx : idx + n]}", weight=1.0)

        norm = math.sqrt(sum(v * v for v in vec))
        if norm <= 1e-12:
            return vec
        return [round(v / norm, 6) for v in vec]

    def _accumulate(self, vec: list[float], feature: str, weight: float) -> None:
        digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
        raw = int.from_bytes(digest, "little", signed=False)
        slot = raw % self.dim
        sign = 1.0 if ((raw >> 63) & 1) == 0 else -1.0
        vec[slot] += sign * weight


def cosine_similarity(a: list[float], b: list[float]) -> float:
    """Compute cosine similarity between two equal-length vectors."""
    if not a or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na <= 1e-12 or nb <= 1e-12:
        return 0.0
    return max(0.0, min(1.0, dot / (na * nb)))


def format_pgvector(vec: list[float]) -> str:
    """Format float vector cleanly for pgvector `%s::vector` casting."""
    return "[" + ",".join(f"{val:.6f}" for val in vec) + "]"
