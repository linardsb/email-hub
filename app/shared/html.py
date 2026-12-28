"""HTML document helpers shared across features."""

from __future__ import annotations

import re

# A doctype may declare entities in an "[...]" part, which holds "<" and ">".
_COMMENT_OR_DOCTYPE_RE = re.compile(
    r"<!--|<!DOCTYPE\b[^<>\[]*(?:\[[^\]]{0,2000}\]\s*)?>\n?", re.IGNORECASE
)
_COMMENT_OR_HTML_OPEN_RE = re.compile(r"<!--|(<html\b[^>]*>)", re.IGNORECASE)


def _search_outside_comments(pattern: re.Pattern[str], html: str) -> re.Match[str] | None:
    """Return the first match of ``pattern`` (whose first alternative is "<!--") outside a comment."""
    match = pattern.search(html)
    while match and match.group() == "<!--":
        comment_end = html.find("-->", match.start() + 2)  # "<!-->" is a whole comment
        if comment_end == -1:
            return None
        match = pattern.search(html, comment_end + 3)
    return match


def find_doctype(html: str) -> re.Match[str] | None:
    """Return the first doctype that is not inside a comment."""
    return _search_outside_comments(_COMMENT_OR_DOCTYPE_RE, html)


def find_html_open(html: str) -> re.Match[str] | None:
    """Return the first ``<html>`` start tag that is not inside a comment (group 1)."""
    return _search_outside_comments(_COMMENT_OR_HTML_OPEN_RE, html)
