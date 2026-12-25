"""Stage 6: Size optimisation — strip comments, clean empty attrs."""

from __future__ import annotations

import re

from app.qa_engine.repair.pipeline import RepairResult

# A conditional opener is one token with the comment that directly follows it: `<!--[if !mso]><!-->`
# and `<!--[if !mso]><!-- -->` are how other clients come to see the content. That token (group 1)
# is kept, and so are both forms of the closer. Any other comment matches the second alternative.
_COMMENT_RE = re.compile(
    r"(<!--\[if\b[^\]<>]*\]\s*>(?:\s*<!--(?:-?>|.*?-->))?)"
    r"|<!--(?!\[if\b)(?!\[endif)(?!\s*<!\[endif)(?:-?>|.*?-->)",
    re.DOTALL | re.IGNORECASE,
)

# Empty style attributes
_EMPTY_STYLE_RE = re.compile(r'\s+style\s*=\s*""\s*', re.IGNORECASE)
_EMPTY_STYLE_SPACE_RE = re.compile(r'\s+style\s*=\s*"\s+"\s*', re.IGNORECASE)


class SizeRepair:
    """Reduce HTML payload: strip comments and clean empty style attrs."""

    @property
    def name(self) -> str:
        return "size"

    def repair(self, html: str) -> RepairResult:
        repairs: list[str] = []
        result = html

        # 1. Strip HTML comments except MSO conditionals
        stripped = _COMMENT_RE.sub(lambda m: m.group(1) or "", result)
        if stripped != result:
            repairs.append("stripped_comments")
            result = stripped

        # 2. Remove empty style="" attributes
        cleaned = _EMPTY_STYLE_RE.sub(" ", result)
        cleaned = _EMPTY_STYLE_SPACE_RE.sub(" ", cleaned)
        if cleaned != result:
            repairs.append("removed_empty_styles")
            result = cleaned

        return RepairResult(html=result, repairs_applied=repairs)
