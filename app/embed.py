"""Embeddings.

The app uses BAAI/bge-small-en-v1.5 (384 dims) through fastembed. The model file is checked
against a pinned sha256, so a silently changed model is an error, not a different result.

The verifier and the tests use `hash_embed`: deterministic feature hashing (words + word bigrams,
signed, L2-normalised, 384 dims). It needs no download and matches canary tokens exactly. It is
lexical, not semantic. RAG_EMBEDDER=hashing makes `embed` use it too.
"""
from __future__ import annotations

import hashlib
import itertools
import os
import re
from pathlib import Path
from typing import Any

import numpy as np

DIM = 384
MODEL = "BAAI/bge-small-en-v1.5"
# fastembed 0.10.0 serves MODEL from Qdrant/bge-small-en-v1.5-onnx-Q (checked 2026-12-15).
MODEL_FILE_SHA256 = "51f1bd0addd6e859e42c2c8021a5e5461385bb676a649f4b269aa445449f2431"
CACHE = Path(os.environ.get("FASTEMBED_CACHE_PATH",
                            Path(__file__).resolve().parent.parent / ".cache" / "fastembed"))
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


def model_file_sha256(cache: Path) -> str:
    files = sorted(cache.glob("models--*/snapshots/*/model_optimized.onnx"))
    if len(files) != 1:
        raise RuntimeError(f"expected one model_optimized.onnx under {cache}, found {len(files)}")
    return hashlib.sha256(files[0].read_bytes()).hexdigest()


class _FastEmbed:
    def __init__(self) -> None:
        from fastembed import TextEmbedding

        self.model: Any = TextEmbedding(MODEL, cache_dir=str(CACHE))
        got = model_file_sha256(CACHE)
        if got != MODEL_FILE_SHA256:
            raise RuntimeError(f"embedding model file changed: sha256 {got}, pinned {MODEL_FILE_SHA256}")

    def __call__(self, text: str) -> np.ndarray:
        return np.asarray(next(iter(self.model.embed([text]))), dtype=np.float32)


_impl: Any = None


def embed(text: str) -> np.ndarray:
    global _impl
    if _impl is None:
        choice = os.environ.get("RAG_EMBEDDER", "fastembed")
        if choice not in ("fastembed", "hashing"):
            raise ValueError(f"RAG_EMBEDDER must be 'fastembed' or 'hashing', not {choice!r}")
        _impl = hash_embed if choice == "hashing" else _FastEmbed()
    result: np.ndarray = _impl(text)
    return result


def to_pgvector(v: np.ndarray) -> str:
    return "[" + ",".join(f"{x:.6f}" for x in v) + "]"
