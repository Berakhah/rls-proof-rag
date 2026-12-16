"""Where a run writes its results, and the env.json that pins what produced them (CLAUDE.md §2.6)."""
from __future__ import annotations

import datetime as dt
import hashlib
import os
import platform
import subprocess
from importlib import metadata
from pathlib import Path
from typing import Any

from app.embed import MODEL, MODEL_FILE_SHA256

ROOT = Path(__file__).resolve().parent.parent

# Defaults already used by probes.leak_bound and recall.build.
SEEDS: dict[str, int] = {"leak_bound": 7, "recall": 1, "bootstrap": 2026}


def git_sha(root: Path = ROOT) -> str:
    try:
        out = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=root,
                             capture_output=True, text=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        return "nogit"
    return out.stdout.strip()


SCHEMA_VERSION = 4  # 2 added schema_version, git_dirty, lockfile_sha256, runs; 3 pins the embedder; 4 adds recall


def git_dirty(root: Path = ROOT) -> bool | None:
    """True if the working tree has uncommitted changes; None if git cannot say."""
    try:
        out = subprocess.run(["git", "status", "--porcelain"], cwd=root,
                             capture_output=True, text=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        return None
    return bool(out.stdout.strip())


def lockfile_sha256(root: Path = ROOT) -> str | None:
    lock = root / "uv.lock"
    return hashlib.sha256(lock.read_bytes()).hexdigest() if lock.exists() else None


def results_dir(root: Path, today: dt.date, sha: str) -> Path:
    return root / "results" / f"{today:%Y-%m-%d}-{sha}"


def env_record(pgvector: str, postgres: str, sha: str) -> dict[str, Any]:
    packages: dict[str, str | None] = {}
    for name in ("psycopg", "numpy", "fastapi", "httpx", "pytest", "fastembed", "pypdf"):
        try:
            packages[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            packages[name] = None
    return {
        "schema_version": SCHEMA_VERSION,
        "git_sha": sha,
        "git_dirty": git_dirty(),
        "lockfile_sha256": lockfile_sha256(),
        "python": platform.python_version(),
        "postgres": postgres,
        "postgres_image": os.environ.get("RLSPROOF_PG_IMAGE") or None,
        "pgvector": pgvector,
        "packages": packages,
        "embedder": "hashing",  # the verifier never uses the real model
        "embed_model": {"name": MODEL, "file_sha256": MODEL_FILE_SHA256},
        "seeds": dict(SEEDS),
    }
