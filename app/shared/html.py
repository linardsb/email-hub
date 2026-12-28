"""HTML document helpers shared across features."""

from __future__ import annotations

import re

# A doctype may declare entities in an "[...]" part, which holds "<" and ">".
_COMMENT_OR_DOCTYPE_RE = re.compile(
    r"<!--|<!DOCTYPE\b[^<>\[]*(?:\[[^\]]{0,2000}\]\s*)?>\n?", re.IGNORECASE
)


def find_doctype(html: str) -> re.Match[str] | None:
    """Return the first doctype that is not inside a comment."""
    match = _COMMENT_OR_DOCTYPE_RE.search(html)
    while match and match.group() == "<!--":
        comment_end = html.find("-->", match.start() + 2)  # "<!-->" is a whole comment
        if comment_end == -1:
            return None
        match = _COMMENT_OR_DOCTYPE_RE.search(html, comment_end + 3)
    return match
