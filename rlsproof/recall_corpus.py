"""Seeded text corpus for the recall study (week 7a spec, Data).

64 topics = 16 domains x 4 aspects. A row is 12 words (7 domain, 3 aspect, 2 filler); a query is
6 words (4 domain, 2 aspect), so a query never equals a row. Vectors come from the pinned model
(or the hashing embedder under pytest) and are cached under a name that carries the corpus hash.
"""
from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from app.embed import DIM, embed

ROOT = Path(__file__).resolve().parent.parent
CACHE_DIR = ROOT / ".cache" / "recall"

DOMAINS: tuple[tuple[str, ...], ...] = (
    ("invoice", "billing", "payment", "refund", "tax", "receipt", "currency", "ledger"),
    ("password", "login", "account", "session", "token", "reset", "credential", "lockout"),
    ("shipment", "warehouse", "carrier", "parcel", "tracking", "pallet", "customs", "freight"),
    ("patient", "clinic", "dosage", "diagnosis", "nurse", "prescription", "ward", "allergy"),
    ("contract", "clause", "liability", "signature", "renewal", "termination", "lawyer", "indemnity"),
    ("server", "outage", "latency", "deploy", "rollback", "cluster", "alert", "uptime"),
    ("recipe", "oven", "flour", "butter", "simmer", "spice", "dough", "garnish"),
    ("salary", "payroll", "bonus", "overtime", "leave", "pension", "timesheet", "benefits"),
    ("lease", "tenant", "landlord", "deposit", "rent", "repair", "inspection", "utilities"),
    ("satellite", "orbit", "antenna", "telemetry", "launch", "payload", "thruster", "ground"),
    ("vaccine", "trial", "placebo", "cohort", "endpoint", "enrollment", "protocol", "efficacy"),
    ("tractor", "harvest", "irrigation", "soil", "fertilizer", "seed", "crop", "yield"),
    ("guitar", "chord", "melody", "tempo", "rehearsal", "amplifier", "lyrics", "concert"),
    ("flight", "boarding", "luggage", "runway", "pilot", "gate", "delay", "airline"),
    ("mortgage", "interest", "loan", "credit", "collateral", "lender", "appraisal", "escrow"),
    ("classroom", "teacher", "homework", "exam", "syllabus", "grade", "lecture", "student"),
)
ASPECTS: tuple[tuple[str, ...], ...] = (
    ("policy", "rule", "requirement", "approval", "standard", "compliance", "guideline", "audit"),
    ("error", "failure", "problem", "complaint", "incident", "defect", "warning", "issue"),
    ("deadline", "schedule", "calendar", "weekly", "quarter", "monday", "overdue", "timeline"),
    ("cost", "budget", "price", "discount", "estimate", "expense", "quote", "savings"),
)
FILLER = ("the", "team", "notes", "update", "about", "with", "for", "this")
TOPICS = len(DOMAINS) * len(ASPECTS)


@dataclass(frozen=True)
class Corpus:
    seed: int
    rows: tuple[str, ...]
    row_topics: tuple[int, ...]
    queries: tuple[str, ...]


def _text(rng: np.random.Generator, topic: int, n_domain: int, n_aspect: int, n_filler: int) -> str:
    d, a = DOMAINS[topic // len(ASPECTS)], ASPECTS[topic % len(ASPECTS)]
    words = [*rng.choice(d, n_domain), *rng.choice(a, n_aspect), *rng.choice(FILLER, n_filler)]
    rng.shuffle(words)
    return " ".join(str(w) for w in words)


def build_corpus(seed: int, n_rows: int, n_queries: int) -> Corpus:
    rng = np.random.default_rng(seed)
    topics = [int(t) for t in rng.integers(0, TOPICS, n_rows)]
    rows = tuple(_text(rng, t, 7, 3, 2) for t in topics)
    queries = tuple(_text(rng, int(t), 4, 2, 0) for t in rng.integers(0, TOPICS, n_queries))
    return Corpus(seed, rows, tuple(topics), queries)


def corpus_hash(c: Corpus) -> str:
    return hashlib.sha256(("\n".join(c.rows) + "\n--\n" + "\n".join(c.queries)).encode()).hexdigest()


def load_vectors(c: Corpus, cache_dir: Path = CACHE_DIR) -> tuple[np.ndarray, np.ndarray, str]:
    """(row vectors, query vectors, sha256 of the cache file). Embeds once, then reads the cache."""
    embedder = os.environ.get("RAG_EMBEDDER", "fastembed")
    name = f"vectors-{embedder}-{c.seed}-{len(c.rows)}-{len(c.queries)}-{corpus_hash(c)[:12]}.npy"
    path = cache_dir / name
    if not path.exists():
        cache_dir.mkdir(parents=True, exist_ok=True)
        allv = np.stack([embed(t) for t in (*c.rows, *c.queries)]).astype(np.float32)
        tmp = path.with_suffix(".tmp.npy")
        np.save(tmp, allv)
        tmp.replace(path)          # a killed run never leaves a half-written cache file
    allv = np.load(path)
    if allv.shape != (len(c.rows) + len(c.queries), DIM):
        raise RuntimeError(f"{path} has shape {allv.shape}, expected {(len(c.rows) + len(c.queries), DIM)}")
    return allv[: len(c.rows)], allv[len(c.rows):], hashlib.sha256(path.read_bytes()).hexdigest()
