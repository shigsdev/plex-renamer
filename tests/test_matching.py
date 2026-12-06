"""Theme matching rules — pure logic, no Plex or network."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import matching  # noqa: E402
from matching import Candidate, find_words, match_movie, match_show  # noqa: E402
from themes import Theme  # noqa: E402

HALLOWEEN = Theme(name="Halloween", words=["halloween", "pumpkin", "holiday"],
                  tmdb_keywords=["halloween"], exclude_words=["horror"])


def movie(**kw):
    base = {"key": "1", "title": "Plain Film", "year": 2000, "summary": "", "genres": [],
            "tmdb_id": None}
    base.update(kw)
    return base


def show(**kw):
    base = {"key": "s1", "title": "Plain Show", "year": 2010, "summary": "", "genres": [],
            "tmdb_id": None}
    base.update(kw)
    return base


def ep(key, title="An Episode", summary="", season=1, episode=1):
    return {"key": key, "title": title, "summary": summary, "season": season,
            "episode": episode, "show_key": "s1"}


# --- find_words ------------------------------------------------------------

def test_find_words_whole_word():
    assert find_words("Pumpkinhead returns", ["pumpkin"]) == []
    assert find_words("The Great Pumpkin", ["pumpkin"]) == ["pumpkin"]
    assert find_words(None, ["x"]) == []
    assert find_words("PUMPKIN patch", ["pumpkin"]) == ["pumpkin"]


def test_find_words_phrases_and_punctuation():
    assert find_words("New Year’s Eve party", ["new year's"]) == ["new year's"]
    assert find_words("A Jack-O-Lantern tale", ["jack o lantern"]) == ["jack o lantern"]
    assert find_words("the 4th of July", ["4th of july"]) == ["4th of july"]
    assert find_words("Valentine's  Day", ["valentine's day"]) == ["valentine's day"]
    assert find_words("trick or treaters", ["trick or treat"]) == []


def test_find_words_keeps_list_order():
    assert find_words("pumpkin on halloween", ["halloween", "pumpkin"]) == ["halloween", "pumpkin"]


# --- movies ----------------------------------------------------------------

def test_movie_title_hit_is_strong_ticked():
    c = match_movie(movie(title="It's the Great Pumpkin"), HALLOWEEN, set())
    assert c.reasons == ['title: "pumpkin"']
    assert (c.tier, c.ticked, c.kind) == ("strong", True, "movie")


def test_movie_tmdb_hit_is_strong():
    c = match_movie(movie(tmdb_id=5), HALLOWEEN, {5})
    assert c.reasons == ["TMDB: halloween"]
    assert c.ticked


def test_movie_genre_hit_is_strong():
    c = match_movie(movie(genres=["Holiday", "Comedy"]), HALLOWEEN, set())
    assert c.reasons == ['genre: "Holiday"']
    assert c.tier == "strong" and c.ticked


def test_movie_summary_only_is_possible_unticked():
    c = match_movie(movie(summary="Kids get lost on Halloween night."), HALLOWEEN, set())
    assert c.reasons == ['summary: "halloween"']
    assert (c.tier, c.ticked) == ("possible", False)


def test_movie_no_hit_is_none():
    assert match_movie(movie(), HALLOWEEN, {99}) is None


def test_movie_exclude_drops():
    m = movie(title="Pumpkin", summary="A horror story.")
    assert match_movie(m, HALLOWEEN, set()) is None


# --- TV --------------------------------------------------------------------

def test_episode_summary_hit_ticked():
    out = match_show(show(), [ep("e1", summary="The kids dress up for Halloween.")], HALLOWEEN, set())
    assert len(out) == 1
    c = out[0]
    assert (c.kind, c.tier, c.ticked, c.show) == ("episode", "episode", True, "Plain Show")
    assert c.reasons == ['summary: "halloween"']


def test_show_level_hit_fans_out_unticked():
    eps = [ep("e1", episode=1), ep("e2", episode=2), ep("e3", episode=3)]
    out = match_show(show(genres=["Holiday"]), eps, HALLOWEEN, set())
    assert [c.key for c in out] == ["e1", "e2", "e3"]
    assert all(c.tier == "show" and not c.ticked for c in out)
    assert out[0].reasons == ['show genre: "Holiday"']


def test_show_tmdb_hit_fans_out():
    out = match_show(show(tmdb_id=7), [ep("e1")], HALLOWEEN, {7})
    assert out[0].reasons == ["show TMDB: halloween"] and not out[0].ticked


def test_episode_and_show_hit_is_ticked_with_both_reasons():
    out = match_show(show(title="Pumpkin Patch Pals"), [ep("e1", title="Halloween Special")],
                     HALLOWEEN, set())
    assert out[0].tier == "episode" and out[0].ticked
    assert out[0].reasons == ['title: "halloween"', 'show title: "pumpkin"']


def test_show_exclude_drops_all_episodes():
    out = match_show(show(genres=["Horror"]), [ep("e1", title="Halloween")], HALLOWEEN, set())
    assert out == []


def test_episode_exclude_drops_only_that_episode():
    eps = [ep("e1", title="Halloween", summary="A horror night."), ep("e2", title="Halloween II")]
    out = match_show(show(), eps, HALLOWEEN, set())
    assert [c.key for c in out] == ["e2"]


def test_episode_with_none_summary():
    out = match_show(show(), [ep("e1", title="Pumpkin Day", summary=None)], HALLOWEEN, set())
    assert out[0].key == "e1"


# --- ordering ----------------------------------------------------------------

def test_ordering():
    def mc(title, year):
        return Candidate(key=title, kind="movie", title=title, year=year, show=None,
                         season=None, episode=None, reasons=[], tier="strong", ticked=True)
    movies = matching.order_movies([mc("b", 2001), mc("a", None), mc("z", 1990)])
    assert [m.title for m in movies] == ["z", "b", "a"]

    def ec(show_title, s, e):
        return Candidate(key=f"{show_title}{s}{e}", kind="episode", title="t", year=None,
                         show=show_title, season=s, episode=e, reasons=[], tier="episode",
                         ticked=True)
    eps = matching.order_episodes([ec("bluey", 2, 1), ec("Arthur", 1, 2), ec("Bluey", 1, 5)])
    assert [(c.show, c.season, c.episode) for c in eps] == [
        ("Arthur", 1, 2), ("Bluey", 1, 5), ("bluey", 2, 1)]


def test_candidate_to_dict():
    c = match_movie(movie(title="Pumpkin"), HALLOWEEN, set())
    d = c.to_dict()
    assert d["key"] == "1" and d["in_playlist"] is False and d["reasons"] == ['title: "pumpkin"']


def test_find_words_plurals():
    assert find_words("Three witches return", ["witch"]) == ["witch"]
    assert find_words("Carving pumpkins", ["pumpkin"]) == ["pumpkin"]
    assert find_words("New Year's Eves", ["new year's eve"]) == ["new year's eve"]
    assert find_words("Pumpkinhead", ["pumpkin"]) == []
    assert find_words("witchcraft", ["witch"]) == []


# --- inside longer words, accents, hint words, Christmas series -------------

CHRISTMAS = Theme(name="Christmas", words=["christmas", "santa", "north pole", "reindeer"],
                  tmdb_keywords=["christmas"], hint_words=["holiday", "december", "noel"])


def test_long_words_match_inside_longer_words():
    assert find_words("Ludachristmas", ["christmas"]) == ["christmas"]
    assert find_words("At Christmastime, Bill is sad", ["christmas"]) == ["christmas"]
    assert find_words("Halloweentown", ["halloween"]) == ["halloween"]


def test_short_words_still_need_a_whole_word():
    assert find_words("Santa Monica? no: Santana", ["santa"]) == ["santa"]
    assert find_words("Santana plays", ["santa"]) == []
    assert find_words("Eastern Promises", ["easter"]) == []
    assert find_words("Pumpkinhead", ["pumpkin"]) == []


def test_accents_are_ignored():
    assert find_words("Noël", ["noel"]) == ["noel"]
    assert find_words("A Noel party", ["noël"]) == ["noël"]


def test_movie_hint_only_is_possible_unticked():
    c = match_movie(movie(summary="A holiday at grandma's."), CHRISTMAS, set())
    assert (c.tier, c.ticked) == ("possible", False)
    assert c.reasons == ['hint: "holiday"']


def test_movie_hint_is_listed_after_real_hits():
    c = match_movie(movie(title="Christmas in December"), CHRISTMAS, set())
    assert (c.tier, c.ticked) == ("strong", True)
    assert c.reasons == ['title: "christmas"', 'hint: "december"']


def test_episode_hint_only_is_possible_unticked():
    out = match_show(show(), [ep("e1", title="Noël"), ep("e2", summary="Nothing festive.")],
                     CHRISTMAS, set())
    assert [(c.key, c.tier, c.ticked, c.reasons) for c in out] == [
        ("e1", "possible", False, ['hint: "noel"'])]


def test_show_level_hints_do_not_fan_out():
    out = match_show(show(summary="A holiday sitcom."), [ep("e1")], CHRISTMAS, set())
    assert out == []


def test_christmas_series_is_ticked_when_tmdb_and_its_own_words_agree():
    s = show(title="Merry Happy Whatever", summary="A family at Christmas.", tmdb_id=9)
    out = match_show(s, [ep("e1"), ep("e2", episode=2)], CHRISTMAS, {9})
    assert all(c.tier == "show" and c.ticked for c in out)
    assert out[0].reasons == ["show TMDB: christmas", 'show summary: "christmas"']


def test_tmdb_only_show_stays_unticked():
    out = match_show(show(tmdb_id=9), [ep("e1")], CHRISTMAS, {9})
    assert (out[0].tier, out[0].ticked) == ("show", False)


def test_show_words_without_tmdb_stay_unticked():
    out = match_show(show(summary="Mr. Roper plays Santa."), [ep("e1")], CHRISTMAS, set())
    assert (out[0].tier, out[0].ticked) == ("show", False)
