"""Token counting with an optional tiktoken backend and a stdlib-only fallback."""


def _count_with_tiktoken(text):
    import tiktoken

    encoding = tiktoken.get_encoding("cl100k_base")
    return len(encoding.encode(text))


def _count_heuristic(text):
    return max(1, round(len(text) / 4))


def count_tokens(text):
    """Return (count, method) for text.

    Uses tiktoken's cl100k_base encoding when importable, otherwise falls
    back to a character-based heuristic (~4 chars per token).
    """
    try:
        return _count_with_tiktoken(text), "tiktoken"
    except ImportError:
        return _count_heuristic(text), "heuristic"
