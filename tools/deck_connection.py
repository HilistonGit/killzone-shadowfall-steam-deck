"""Resolve the Steam Deck host without committing machine-specific settings."""
import os
from pathlib import Path


def deck_host(workspace: Path, override: str | None = None) -> str:
    host = (override or os.environ.get("KZSF_DECK_HOST", "")).strip()
    settings = workspace / "environment/ssh/host"
    if not host and settings.is_file():
        host = settings.read_text(encoding="utf-8").strip()
    if not host or any(char.isspace() for char in host):
        raise ValueError("Set KZSF_DECK_HOST or write the hostname to environment/ssh/host.")
    return host
