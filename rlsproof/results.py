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

ROOT = Path(__file__).resolve().parent.parent

# Defaults already used by probes.leak_bound, recall.build and the fastembed projection in embed.py.
SEEDS: dict[str, int] = {"leak_bound": 7, "recall": 1, "fastembed_projection": 0}


def git_sha(root: Path = ROOT) -> str:
    try:
        out = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=root,
                             capture_output=True, text=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        return "nogit"
    return out.stdout.strip()


SCHEMA_VERSION = 2  # 1 = Phase 0 env.json; 2 adds schema_version, git_dirty, lockfile_sha256, runs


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
    for name in ("psycopg", "numpy", "fastapi", "httpx", "pytest"):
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
        "postgres_image": os.environ.get("RLSPROOF_PG_IMAGE"),
        "pgvector": pgvector,
        "packages": packages,
        "embedder": os.environ.get("RAG_EMBEDDER", "hashing"),
        "seeds": dict(SEEDS),
    }
