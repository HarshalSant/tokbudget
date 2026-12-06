import pytest

from tokbudget import counting


def test_heuristic_is_about_four_chars_per_token(monkeypatch):
    monkeypatch.setattr(
        counting, "_count_with_tiktoken", lambda text: (_ for _ in ()).throw(ImportError())
    )
    text = "a" * 400
    count, method = counting.count_tokens(text)
    assert method == "heuristic"
    assert count == 100


def test_heuristic_never_returns_zero(monkeypatch):
    monkeypatch.setattr(
        counting, "_count_with_tiktoken", lambda text: (_ for _ in ()).throw(ImportError())
    )
    count, method = counting.count_tokens("")
    assert method == "heuristic"
    assert count >= 1


def test_heuristic_short_text(monkeypatch):
    monkeypatch.setattr(
        counting, "_count_with_tiktoken", lambda text: (_ for _ in ()).throw(ImportError())
    )
    count, method = counting.count_tokens("hi")
    assert count == 1
    assert method == "heuristic"


def test_tiktoken_used_when_available():
    pytest.importorskip("tiktoken")
    count, method = counting.count_tokens("hello world")
    assert method == "tiktoken"
    assert count > 0
