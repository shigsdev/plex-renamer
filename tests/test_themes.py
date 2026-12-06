"""Theme storage: built-in themes plus the owner's own (themes.user.json)."""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import themes  # noqa: E402
from themes import Theme  # noqa: E402

BUILTINS = {"Halloween", "Christmas", "Thanksgiving", "Hanukkah",
            "Valentine's Day", "Easter", "Fourth of July", "New Year's"}


@pytest.fixture(autouse=True)
def user_file(tmp_path, monkeypatch):
    path = tmp_path / "themes.user.json"
    monkeypatch.setattr(themes, "USER_FILE", str(path))
    return path


def test_builtins_load():
    loaded = themes.load_themes()
    assert set(loaded) == BUILTINS
    assert "pumpkin" in loaded["Halloween"].words
    assert all(t.builtin for t in loaded.values())


def test_save_user_theme_adds_custom():
    themes.save_user_theme(Theme(name="Super Bowl", words=["super bowl"], tmdb_keywords=[]))
    loaded = themes.load_themes()
    assert "Super Bowl" in loaded
    assert loaded["Super Bowl"].builtin is False
    assert len(loaded) == len(BUILTINS) + 1


def test_save_user_theme_case_insensitive_override():
    themes.save_user_theme(Theme(name="halloween", words=["spooky"], tmdb_keywords=[]))
    assert themes.get_theme("Halloween").words == ["spooky"]
    assert themes.get_theme("HALLOWEEN").builtin is False
    names = [n for n in themes.load_themes() if n.lower() == "halloween"]
    assert len(names) == 1


def test_save_user_theme_rejects_empty():
    with pytest.raises(ValueError, match="at least one search word or TMDB tag"):
        themes.save_user_theme(Theme(name="Nothing", words=[" "], tmdb_keywords=[]))
    with pytest.raises(ValueError, match="needs a name"):
        themes.save_user_theme(Theme(name="  ", words=["x"], tmdb_keywords=[]))


def test_save_cleans_words():
    themes.save_user_theme(Theme(name="Spring", words=[" Bunny ", "bunny", "", "eggs"],
                                 tmdb_keywords=["easter", "Easter"]))
    t = themes.get_theme("spring")
    assert t.words == ["Bunny", "eggs"]
    assert t.tmdb_keywords == ["easter"]


def test_delete_override_restores_builtin():
    themes.save_user_theme(Theme(name="Halloween", words=["spooky"], tmdb_keywords=[]))
    assert themes.delete_user_theme("halloween") is True
    t = themes.get_theme("Halloween")
    assert "pumpkin" in t.words and t.builtin
    assert themes.delete_user_theme("nope") is False


def test_missing_user_file_is_fine(user_file):
    assert not user_file.exists()
    assert set(themes.load_themes()) == BUILTINS
    assert themes.get_theme("Nope") is None


def test_to_dict_round_trip():
    d = themes.get_theme("Christmas").to_dict()
    assert d["name"] == "Christmas" and d["builtin"] is True
    assert set(d) == {"name", "words", "tmdb_keywords", "exclude_words", "hint_words", "builtin"}


def test_christmas_has_hint_words():
    assert {"holiday", "december", "noel"} <= set(themes.get_theme("Christmas").hint_words)


def test_hint_words_are_saved_and_cleaned():
    themes.save_user_theme(Theme(name="Winter", words=["snow"], tmdb_keywords=[],
                                 hint_words=[" Cold ", "cold", ""]))
    assert themes.get_theme("winter").hint_words == ["Cold"]
