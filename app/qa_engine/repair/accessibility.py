"""Stage 4: Accessibility structural fixes — lang, role, scope, alt."""

from __future__ import annotations

import re

from app.qa_engine.repair.pipeline import RepairResult

# The attributes of a tag. Quoted values and Liquid tags are read whole, since both may hold ">".
# As in HTML, a quote opens a value only after "="; a stray quote is an ordinary character.
_ATTRS = (
    r"""((?:[^<>={]|=(?!\s*["'])|=\s*"[^"]*"|=\s*'[^']*'"""
    r"""|\{(?![{%])|\{%[^%]{0,500}%\}|\{\{[^{}]{0,500}\}\})*)"""
)

# An ordinary comment, read whole so that the tags written in it are left alone. Conditional
# comments are not matched: the markup in an Outlook-only block is real. A comment left open runs
# to the end of the document, as it does in a browser.
_COMMENT = r"<!--(?!\[if\b)(?!\s*<!\[endif)(?:-?>|.*?(?:-->|\Z))"


def _tag_re(name: str) -> re.Pattern[str]:
    """Match an ordinary comment, or the tag ``name`` with its attributes in group 1."""
    return re.compile(rf"{_COMMENT}|<{name}\b{_ATTRS}>", re.IGNORECASE | re.DOTALL)


def find_tag(pattern: re.Pattern[str], html: str) -> re.Match[str] | None:
    """Return the first tag ``pattern`` matches outside ordinary comments."""
    return next((m for m in pattern.finditer(html) if m.group(1) is not None), None)


HTML_TAG_RE = _tag_re("html")
_LANG_ATTR_RE = re.compile(r"\blang\s*=", re.IGNORECASE)

# Layout table: <table> without data-content attribute
_TABLE_RE = _tag_re("table")
_ROLE_ATTR_RE = re.compile(r"\brole\s*=", re.IGNORECASE)
_DATA_CONTENT_RE = re.compile(r"\bdata-content\b", re.IGNORECASE)

_TH_RE = _tag_re("th")
_SCOPE_ATTR_RE = re.compile(r"\bscope\s*=", re.IGNORECASE)

_IMG_RE = _tag_re("img")
_ALT_ATTR_RE = re.compile(r"\balt\s*=", re.IGNORECASE)


class AccessibilityRepair:
    """Add missing accessibility attributes (lang, role, scope, alt)."""

    @property
    def name(self) -> str:
        return "accessibility"

    def repair(self, html: str) -> RepairResult:
        repairs: list[str] = []
        warnings: list[str] = []
        result = html

        # 1. Add lang="en" to <html> if missing
        html_match = find_tag(HTML_TAG_RE, result)
        if html_match and not _LANG_ATTR_RE.search(html_match.group(1)):
            insert_pos = html_match.end() - 1
            result = result[:insert_pos] + ' lang="en"' + result[insert_pos:]
            repairs.append("added_lang")

        # 2. Add role="presentation" to layout tables (those without data-content)
        table_count = 0

        def _add_role(m: re.Match[str]) -> str:
            nonlocal table_count
            attrs = m.group(1)
            if attrs is None or _ROLE_ATTR_RE.search(attrs) or _DATA_CONTENT_RE.search(attrs):
                return m.group(0)
            table_count += 1
            return f'{m.group(0)[:-1]} role="presentation">'

        result = _TABLE_RE.sub(_add_role, result)
        if table_count:
            repairs.append(f"added_role_presentation_{table_count}")

        # 3. Add scope="col" to <th> elements missing scope
        th_count = 0

        def _add_scope(m: re.Match[str]) -> str:
            nonlocal th_count
            attrs = m.group(1)
            if attrs is None or _SCOPE_ATTR_RE.search(attrs):
                return m.group(0)
            th_count += 1
            return f'{m.group(0)[:-1]} scope="col">'

        result = _TH_RE.sub(_add_scope, result)
        if th_count:
            repairs.append(f"added_scope_{th_count}")

        # 4. Add alt="" to images missing alt attribute
        img_count = 0

        def _add_alt(m: re.Match[str]) -> str:
            nonlocal img_count
            attrs = m.group(1)
            if attrs is None or _ALT_ATTR_RE.search(attrs):
                return m.group(0)
            img_count += 1
            tag = m.group(0)
            # Insert before " />" or ">". A "/" right after an unquoted value belongs to the value.
            before_end = tag[:-1].rstrip()
            if before_end.endswith(("'/", '"/')) or before_end[-2:-1].isspace():
                before_end = before_end.removesuffix("/").rstrip()
            return f'{before_end} alt=""{tag[len(before_end) :]}'

        result = _IMG_RE.sub(_add_alt, result)
        if img_count:
            repairs.append(f"added_empty_alt_{img_count}")
            warnings.append(
                f'accessibility.empty_alt: {img_count} image(s) given alt="" — '
                "review for meaningful alt text"
            )

        return RepairResult(html=result, repairs_applied=repairs, warnings=warnings)
