import hashlib

import numpy as np
import pytest

from app import embed as E


def test_hashing_is_384_dim_unit_vector():
    v = E.hash_embed("night shift handover")
    assert v.shape == (384,) and abs(float(np.linalg.norm(v)) - 1.0) < 1e-6


def test_model_file_hash_is_read_from_the_snapshot(tmp_path):
    snap = tmp_path / "models--Qdrant--bge-small-en-v1.5-onnx-Q" / "snapshots" / "abc"
    snap.mkdir(parents=True)
    (snap / "model_optimized.onnx").write_bytes(b"model")
    assert E.model_file_sha256(tmp_path) == hashlib.sha256(b"model").hexdigest()


def test_missing_model_file_is_an_error(tmp_path):
    with pytest.raises(RuntimeError, match="model_optimized.onnx"):
        E.model_file_sha256(tmp_path)


def test_unknown_embedder_is_refused(monkeypatch):
    monkeypatch.setattr(E, "_impl", None)
    monkeypatch.setenv("RAG_EMBEDDER", "fastembedd")
    with pytest.raises(ValueError, match="RAG_EMBEDDER"):
        E.embed("x")


def test_pins_match_the_global_constraints():
    assert E.MODEL == "BAAI/bge-small-en-v1.5"
    assert E.MODEL_FILE_SHA256 == "51f1bd0addd6e859e42c2c8021a5e5461385bb676a649f4b269aa445449f2431"
