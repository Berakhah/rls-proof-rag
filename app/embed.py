"""Embeddings.

Default: a deterministic feature-hashing embedder (words + word bigrams, signed hashing,
L2-normalised, 256 dims). It runs on any CPU with no model download, so CI and the security
oracle are fully reproducible. It is a lexical embedder, not a semantic one.

For semantic search, set RAG_EMBEDDER=fastembed (needs `pip install fastembed` and a one-time
model download). The schema expects 256 dims, so the fastembed output is projected down with
a fixed random projection.
"""
from __future__ import annotations

import hashlib
import itertools
import os
import re

import numpy as np

DIM = 384
_TOKEN = re.compile(r"[a-z0-9][a-z0-9\-]*")


def _h(token: str) -> tuple[int, float]:
    d = hashlib.blake2b(token.encode(), digest_size=8).digest()
    n = int.from_bytes(d, "little")
    return n % DIM, (1.0 if (n >> 63) & 1 else -1.0)


def hash_embed(text: str) -> np.ndarray:
    toks = _TOKEN.findall(text.lower())
    v = np.zeros(DIM, dtype=np.float32)
    for t in toks:
        i, s = _h(t)
        v[i] += s
    for a, b in itertools.pairwise(toks):
        i, s = _h(a + " " + b)
        v[i] += 0.5 * s
    n = float(np.linalg.norm(v))
    if n == 0.0:
        v[0] = 1.0
        return v
    return v / n


class _FastEmbed:
    def __init__(self) -> None:
        from fastembed import TextEmbedding  # optional dependency

        self.model = TextEmbedding("BAAI/bge-small-en-v1.5")
        rng = np.random.default_rng(0)
        self.proj = rng.standard_normal((384, DIM)).astype(np.float32) / np.sqrt(DIM)

    def __call__(self, text: str) -> np.ndarray:
        v: np.ndarray = next(iter(self.model.embed([text]))) @ self.proj
        unit: np.ndarray = v / np.linalg.norm(v)
        return unit


_impl = None


def embed(text: str) -> np.ndarray:
    global _impl
    if _impl is None:
        _impl = _FastEmbed() if os.environ.get("RAG_EMBEDDER") == "fastembed" else hash_embed
    return _impl(text)


def to_pgvector(v: np.ndarray) -> str:
    return "[" + ",".join(f"{x:.6f}" for x in v) + "]"
