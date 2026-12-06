#!/usr/bin/env python3
"""
themes.py — Themes for the Themed Playlists page.

Built-in themes ship in ``themes.json`` (tracked). The owner's own themes, and
their edits to built-in ones, live in ``themes.user.json`` (gitignored). A user
theme whose name matches a built-in one case-insensitively replaces it.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field

_HERE = os.path.dirname(os.path.abspath(__file__))
BUILTIN_FILE = os.path.join(_HERE, "themes.json")
USER_FILE = os.path.join(_HERE, "themes.user.json")


@dataclass
class Theme:
    name: str
    words: list[str]
    tmdb_keywords: list[str]
    exclude_words: list[str] = field(default_factory=list)
    # "Maybe" words: a hit alone is shown as possible, unticked (e.g. "holiday").
    hint_words: list[str] = field(default_factory=list)
    builtin: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


def _clean(values: list[str] | None) -> list[str]:
    """Strip, drop blanks and case-insensitive duplicates, keep first spelling."""
    out: list[str] = []
    seen: set[str] = set()
    for v in values or []:
        v = (v or "").strip()
        if v and v.lower() not in seen:
            seen.add(v.lower())
            out.append(v)
    return out


def _read(path: str) -> list[dict]:
    if not os.path.isfile(path):
        return []
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    return data if isinstance(data, list) else []


def _from_dict(d: dict, builtin: bool) -> Theme:
    return Theme(
        name=d.get("name", "").strip(),
        words=_clean(d.get("words")),
        tmdb_keywords=_clean(d.get("tmdb_keywords")),
        exclude_words=_clean(d.get("exclude_words")),
        hint_words=_clean(d.get("hint_words")),
        builtin=builtin,
    )


def _user_entries() -> list[dict]:
    return _read(USER_FILE)


def _write_user(entries: list[dict]) -> None:
    with open(USER_FILE, "w", encoding="utf-8") as fh:
        json.dump(entries, fh, indent=2, ensure_ascii=False)


def load_themes() -> dict[str, Theme]:
    """All themes, keyed by name as stored, sorted by name."""
    by_lower: dict[str, Theme] = {}
    for d in _read(BUILTIN_FILE):
        t = _from_dict(d, builtin=True)
        by_lower[t.name.lower()] = t
    for d in _user_entries():
        t = _from_dict(d, builtin=False)
        if t.name:
            by_lower[t.name.lower()] = t
    return {t.name: t for t in sorted(by_lower.values(), key=lambda t: t.name.lower())}


def get_theme(name: str) -> Theme | None:
    want = (name or "").strip().lower()
    for t in load_themes().values():
        if t.name.lower() == want:
            return t
    return None


def save_user_theme(theme: Theme) -> None:
    t = _from_dict(theme.to_dict(), builtin=False)
    if not t.name:
        raise ValueError("A theme needs a name.")
    if not t.words and not t.tmdb_keywords:
        raise ValueError("A theme needs at least one search word or TMDB tag.")
    entries = [e for e in _user_entries() if e.get("name", "").strip().lower() != t.name.lower()]
    d = t.to_dict()
    d.pop("builtin")
    entries.append(d)
    _write_user(entries)


def delete_user_theme(name: str) -> bool:
    """Remove the owner's entry only; a deleted override falls back to the built-in."""
    want = (name or "").strip().lower()
    entries = _user_entries()
    kept = [e for e in entries if e.get("name", "").strip().lower() != want]
    if len(kept) == len(entries):
        return False
    _write_user(kept)
    return True
