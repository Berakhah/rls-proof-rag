"""Where a run writes its results, and the env.json that pins what produced them (CLAUDE.md §2.6)."""
from __future__ import annotations

import datetime as dt
import os
import platform
import subprocess
from importlib import metadata
from pathlib import Path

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


def results_dir(root: Path, today: dt.date, sha: str) -> Path:
    return root / "results" / f"{today:%Y-%m-%d}-{sha}"


def env_record(pgvector: str, postgres: str, sha: str) -> dict:
    packages: dict[str, str | None] = {}
    for name in ("psycopg", "numpy", "fastapi", "httpx", "pytest"):
        try:
            packages[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            packages[name] = None
    return {
        "git_sha": sha,
        "python": platform.python_version(),
        "postgres": postgres,
        "pgvector": pgvector,
        "packages": packages,
        "embedder": os.environ.get("RAG_EMBEDDER", "hashing"),
        "seeds": dict(SEEDS),
    }
