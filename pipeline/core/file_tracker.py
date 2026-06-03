"""File deduplication via SHA-256 hashing.

Used by the ingest step to skip files that have already been
ingested into the Zep graph.
"""

from __future__ import annotations

import hashlib
from pathlib import Path


def file_hash(path: Path, chunk_bytes: int = 65536) -> str:
    """Return hex SHA-256 of *path* content."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(chunk_bytes), b""):
            h.update(chunk)
    return h.hexdigest()


def text_hash(text: str) -> str:
    """Return hex SHA-256 of a string (UTF-8 encoded)."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
