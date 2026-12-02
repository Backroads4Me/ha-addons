"""File and import-code rules for LibreCoach downloads and imports.

This module imports nothing from Home Assistant so the rules can be tested
directly. `files.py` wraps them in Home Assistant views and a service.
"""
from __future__ import annotations

import re
import secrets
from pathlib import Path

# The names Node-RED writes: letters, digits, dot, underscore, and hyphen. The
# config export derives its name from the coach's make, model, and year through
# the same allowlist (export_ha_config.js).
_FILENAME_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")

# Single-use import codes outlive a slow owner choosing a file, not a session.
IMPORT_CODE_TTL = 15 * 60


def is_valid_filename(name: object) -> bool:
    """Return True for a bare export filename that cannot leave its folder."""
    return (
        isinstance(name, str)
        and _FILENAME_RE.fullmatch(name) is not None
        and name not in (".", "..")
    )


def resolve_export(export_dir: Path, name: object) -> Path | None:
    """Return the path of `name` directly inside `export_dir`, or None."""
    if not is_valid_filename(name):
        return None
    base = export_dir.resolve()
    candidate = (base / name).resolve()
    if candidate.parent != base:
        return None
    return candidate


def stale_exports(export_dir: Path, now: float, max_age: float) -> list[Path]:
    """Return regular files in `export_dir` last modified over `max_age` ago."""
    if not export_dir.is_dir():
        return []
    stale = []
    for entry in export_dir.iterdir():
        if entry.is_symlink() or not entry.is_file():
            continue
        if now - entry.stat().st_mtime > max_age:
            stale.append(entry)
    return stale


class ImportCodes:
    """Single-use codes that tie an import upload to a signed page load.

    The import page is reached through a signed link, which Home Assistant
    accepts for GET only. The page carries one of these codes, and the upload
    must present it, so only someone who loaded a signed page can import.
    """

    def __init__(self, ttl: float = IMPORT_CODE_TTL) -> None:
        self._ttl = ttl
        self._codes: dict[str, float] = {}

    def mint(self, now: float) -> str:
        self._purge(now)
        code = secrets.token_urlsafe(32)
        self._codes[code] = now + self._ttl
        return code

    def take(self, code: object, now: float) -> float | None:
        """Remove a live code and return its expiry, or None if not live."""
        self._purge(now)
        if not isinstance(code, str):
            return None
        return self._codes.pop(code, None)

    def restore(self, code: str, expiry: float, now: float) -> None:
        """Put back a code whose upload failed, so the owner can retry."""
        if expiry > now:
            self._codes[code] = expiry

    def _purge(self, now: float) -> None:
        for code in [c for c, expiry in self._codes.items() if expiry <= now]:
            del self._codes[code]
