#!/usr/bin/env python3
"""
matching.py — Decide which movies and TV episodes fit a theme.

Pure logic (no Plex, no network), so it is fully unit-tested. Inputs are the
plain dicts plex_client produces; outputs are Candidates for the review list.

Rules (from the design):
  Movies  — title / genre / TMDB hit → "strong", ticked.
            Summary-only hit       → "possible", unticked.
  TV      — Episode title/summary hit → "episode", ticked.
            Show-level-only hit (show title, genres, summary, TMDB tag) fans
            out to every episode of the show → "show", unticked.
  Exclude — an exclude word in a movie/episode drops it; on a show it drops
            every episode of that show.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from functools import lru_cache

from themes import Theme

_SEP = r"[\s\-.]+"
_APOS = "['’]?"


@lru_cache(maxsize=1024)
def _pattern(word: str) -> re.Pattern:
    tokens = [t for t in re.split(r"[\s\-.]+", word.strip().lower()) if t]
    parts = [re.escape(t).replace("'", _APOS).replace("’", _APOS) for t in tokens]
    # Plurals count ("witch" matches "witches"), longer words don't ("witchcraft").
    return re.compile(r"(?<!\w)" + _SEP.join(parts) + r"(?:e?s)?(?!\w)", re.IGNORECASE)


def find_words(text: str | None, words: list[str]) -> list[str]:
    """The listed words/phrases found in ``text``, in list order (whole phrases only)."""
    if not text:
        return []
    return [w for w in words if w.strip() and _pattern(w).search(text)]


@dataclass
class Candidate:
    key: str
    kind: str            # "movie" | "episode"
    title: str
    year: int | None
    show: str | None
    season: int | None
    episode: int | None
    reasons: list[str]
    tier: str            # "strong" | "possible" | "episode" | "show"
    ticked: bool
    in_playlist: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


def _tag(theme: Theme) -> str:
    return theme.tmdb_keywords[0] if theme.tmdb_keywords else "tag"


def _excluded(item: dict, theme: Theme, *, genres: bool) -> bool:
    if not theme.exclude_words:
        return False
    texts = [item.get("title"), item.get("summary")]
    if genres:
        texts += item.get("genres") or []
    return any(find_words(t, theme.exclude_words) for t in texts)


def _strong_reasons(item: dict, theme: Theme, tmdb_ids: set[int], prefix: str = "") -> list[str]:
    reasons = [f'{prefix}title: "{w}"' for w in find_words(item.get("title"), theme.words)]
    for g in item.get("genres") or []:
        if find_words(g, theme.words):
            reasons.append(f'{prefix}genre: "{g}"')
    if item.get("tmdb_id") is not None and item["tmdb_id"] in tmdb_ids:
        reasons.append(f"{prefix}TMDB: {_tag(theme)}")
    return reasons


def _summary_reasons(item: dict, theme: Theme, prefix: str = "") -> list[str]:
    return [f'{prefix}summary: "{w}"' for w in find_words(item.get("summary"), theme.words)]


def match_movie(movie: dict, theme: Theme, tmdb_ids: set[int]) -> Candidate | None:
    if _excluded(movie, theme, genres=True):
        return None
    strong = _strong_reasons(movie, theme, tmdb_ids)
    summary = _summary_reasons(movie, theme)
    if not strong and not summary:
        return None
    return Candidate(
        key=movie["key"], kind="movie", title=movie.get("title") or "", year=movie.get("year"),
        show=None, season=None, episode=None, reasons=strong + summary,
        tier="strong" if strong else "possible", ticked=bool(strong),
    )


def match_show(show: dict, episodes: list[dict], theme: Theme,
               tmdb_ids: set[int]) -> list[Candidate]:
    if _excluded(show, theme, genres=True):
        return []
    show_reasons = (_strong_reasons(show, theme, tmdb_ids, prefix="show ")
                    + _summary_reasons(show, theme, prefix="show "))
    out: list[Candidate] = []
    for e in episodes:
        if _excluded(e, theme, genres=False):
            continue
        own = ([f'title: "{w}"' for w in find_words(e.get("title"), theme.words)]
               + _summary_reasons(e, theme))
        if own:
            tier, ticked, reasons = "episode", True, own + show_reasons
        elif show_reasons:
            tier, ticked, reasons = "show", False, list(show_reasons)
        else:
            continue
        out.append(Candidate(
            key=e["key"], kind="episode", title=e.get("title") or "", year=None,
            show=show.get("title") or "", season=e.get("season"), episode=e.get("episode"),
            reasons=reasons, tier=tier, ticked=ticked,
        ))
    return out


def order_movies(cands: list[Candidate]) -> list[Candidate]:
    return sorted(cands, key=lambda c: (c.year is None, c.year or 0, c.title.lower()))


def order_episodes(cands: list[Candidate]) -> list[Candidate]:
    return sorted(cands, key=lambda c: ((c.show or "").lower(), c.season or 0, c.episode or 0))
