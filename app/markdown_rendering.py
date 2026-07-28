from __future__ import annotations

from functools import lru_cache

from markdown_it import MarkdownIt


@lru_cache(maxsize=1)
def markdown_renderer() -> MarkdownIt:
    # js-default is safe by default: raw HTML is disabled, tables and
    # strikethrough are enabled.
    return MarkdownIt(
        "js-default",
        {
            "html": False,
            "breaks": False,
            "linkify": False,
            "typographer": False,
        },
    )


def render_markdown(source: str) -> str:
    return markdown_renderer().render(source or "")
