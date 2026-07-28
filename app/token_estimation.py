from __future__ import annotations

from functools import lru_cache
from math import ceil

import tiktoken


ESTIMATION_ENCODING = "o200k_base"


@lru_cache(maxsize=1)
def estimator():
    try:
        return tiktoken.get_encoding(ESTIMATION_ENCODING)
    except Exception:
        return None


def estimate_tokens(*parts: str) -> int:
    text = "\n\n".join(part for part in parts if part)
    encoding = estimator()
    if encoding is not None:
        return len(encoding.encode(text))
    # Offline fallback. UTF-8 byte length tracks multilingual token counts
    # more consistently than character count, but remains an approximation.
    return max(1, ceil(len(text.encode("utf-8")) / 3.2))


def estimation_method() -> str:
    return (
        ESTIMATION_ENCODING
        if estimator() is not None
        else "UTF-8 heuristic (offline fallback)"
    )
