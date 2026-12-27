"""Email-specific CSS compiler.

Edits the author's CSS in place: only the declarations the ontology or a CSS variable changes
are touched. Everything else stays byte-for-byte as written, because later steps find values
such as brand colours and font stacks by their exact text.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass

from app.ai.shared import sanitize_html_xss
from app.core.config import get_settings
from app.core.logging import get_logger
from app.email_engine.exceptions import UnknownTargetClientError
from app.knowledge.ontology.registry import OntologyRegistry, load_ontology

from .conversions import (
    CSSConversion,
    get_conversions_for_property,
    resolve_css_variables,
    should_remove_property,
)
from .inliner import inline_styles
from .scanner import collapse, is_balanced, rewrite_declarations
from .shorthand import expand_declaration

logger = get_logger(__name__)

# Where a part of the document starts that matters here: a comment, which stays untouched (that
# is what protects MSO blocks), a <style> element, or a style attribute.
_PART_RE = re.compile(
    r"""(?P<comment><!--)
      | (?P<element><style\b[^<>]{0,2000}>)
      | (?P<attribute>(?<![\w-])style\s{0,20}=\s{0,20}(?P<quote>["']))""",
    re.IGNORECASE | re.VERBOSE,
)
_STYLE_END_RE = re.compile(r"</style", re.IGNORECASE)
_QUOTE_ENTITIES = {'"': "&quot;", "'": "&#39;"}


def resolve_target_clients(requested: list[str] | None, registry: OntologyRegistry) -> list[str]:
    """Return the clients to compile for: the request, otherwise Settings.

    Refuses any id the ontology does not know. ``get_support`` reads a missing
    (property, client) pair as full support, so an unknown id would silently
    switch off every removal and conversion for that client.
    """
    targets = requested or get_settings().email_engine.css_compiler_target_clients
    unknown = [cid for cid in targets if registry.get_client(cid) is None]
    if unknown:
        source = "" if requested else " in EMAIL_ENGINE__CSS_COMPILER_TARGET_CLIENTS"
        msg = (
            f"Unknown CSS compiler target clients{source}: {', '.join(unknown)}. "
            "Valid client ids are listed at GET /api/v1/ontology/clients."
        )
        raise UnknownTargetClientError(msg)
    return list(targets)


@dataclass(frozen=True)
class CompilationResult:
    """Result of CSS compilation."""

    html: str
    original_size: int
    compiled_size: int
    removed_properties: list[str]
    conversions: list[CSSConversion]
    warnings: list[str]
    compile_time_ms: float


@dataclass(frozen=True)
class OptimizedCSS:
    """Result of CSS optimization (stages 1-5 only, no inlining).

    HTML contains optimized <style> blocks ready for external inliner (e.g. Maizzle/Juice).
    """

    html: str
    removed_properties: list[str]
    conversions: list[CSSConversion]
    warnings: list[str]
    optimize_time_ms: float


class EmailCSSCompiler:
    """Email-specific CSS compiler with ontology-driven optimization.

    Pipeline stages:
    1. Parse — find the CSS in <style> blocks + inline styles
    2. Analyze — cross-reference against ontology support matrix
    3. Transform — apply conversions for unsupported properties
    4. Eliminate — remove properties with zero support across all targets
    5. Optimize — collapse whitespace and comments in <style> blocks
    6. Inline — copy rules to inline style attributes where no surviving rule needs them
    7. Output — sanitized final HTML
    """

    def __init__(
        self,
        target_clients: list[str] | None = None,
        css_variables: dict[str, str] | None = None,
    ) -> None:
        self._css_variables = css_variables or {}
        self._registry: OntologyRegistry | None = None
        self._target_clients = resolve_target_clients(target_clients, self.registry)

    @property
    def target_clients(self) -> list[str]:
        return list(self._target_clients)

    @property
    def registry(self) -> OntologyRegistry:
        if self._registry is None:
            self._registry = load_ontology()
        return self._registry

    def compile(self, html: str) -> CompilationResult:
        """Run the full CSS compilation pipeline."""
        start = time.monotonic()
        original_size = len(html.encode("utf-8"))
        stage_timings: dict[str, float] = {}

        # Stages 1-5: Parse, Analyze, Transform, Eliminate, Optimize
        t0 = time.monotonic()
        optimized_html, removed, conversions, warnings = self._optimize(html)
        stage_timings["optimize"] = (time.monotonic() - t0) * 1000

        # Stage 6: Inline
        t0 = time.monotonic()
        result_html = inline_styles(optimized_html)
        stage_timings["inline"] = (time.monotonic() - t0) * 1000

        # Stage 7: Output — sanitize
        t0 = time.monotonic()
        result_html = sanitize_html_xss(result_html)
        compiled_size = len(result_html.encode("utf-8"))
        stage_timings["sanitize"] = (time.monotonic() - t0) * 1000

        compile_time = (time.monotonic() - start) * 1000

        logger.info(
            "css_compiler.compile_completed",
            original_size=original_size,
            compiled_size=compiled_size,
            reduction_pct=round((1 - compiled_size / original_size) * 100, 1)
            if original_size > 0
            else 0,
            removed_count=len(removed),
            conversion_count=len(conversions),
            target_clients=self._target_clients,
            compile_time_ms=round(compile_time, 2),
            **{f"stage_{k}_ms": round(v, 2) for k, v in stage_timings.items()},
        )

        return CompilationResult(
            html=result_html,
            original_size=original_size,
            compiled_size=compiled_size,
            removed_properties=removed,
            conversions=conversions,
            warnings=warnings,
            compile_time_ms=round(compile_time, 2),
        )

    def optimize_css(self, html: str) -> OptimizedCSS:
        """Run CSS optimization stages 1-5 only (no inlining).

        Produces HTML with optimized <style> blocks, ready for an external
        inliner like Maizzle/Juice to convert to inline styles. Skips stage 6
        (BeautifulSoup inlining) and stage 7 (XSS sanitization — caller is
        responsible for sanitizing after inlining).

        Use this before sending HTML to the Maizzle sidecar: ontology-driven
        optimization reduces CSS rules before Juice inlines them.
        """
        start = time.monotonic()

        optimized_html, removed, conversions, warnings = self._optimize(html)

        optimize_time = (time.monotonic() - start) * 1000

        logger.info(
            "css_compiler.optimize_completed",
            removed_count=len(removed),
            conversion_count=len(conversions),
            target_clients=self._target_clients,
            optimize_time_ms=round(optimize_time, 2),
        )

        return OptimizedCSS(
            html=optimized_html,
            removed_properties=removed,
            conversions=conversions,
            warnings=warnings,
            optimize_time_ms=round(optimize_time, 2),
        )

    def _optimize(self, html: str) -> tuple[str, list[str], list[CSSConversion], list[str]]:
        """Run stages 1-5 in one pass over the document.

        Returns (html, removed, conversions, warnings).
        """
        removed: list[str] = []
        conversions: list[CSSConversion] = []
        warnings: list[str] = []

        def rewrite(css: str) -> str:
            if self._css_variables:
                css = resolve_css_variables(css, self._css_variables)
            return rewrite_declarations(
                css,
                lambda prop, value, important: self._transform_declaration(
                    prop, value, important, removed, conversions
                ),
            )

        pieces: list[str] = []
        done = pos = 0
        while part := _PART_RE.search(html, pos):
            pos = part.end()
            if part.lastgroup == "comment":
                # "<!-->" is a whole comment, so its end may overlap its start.
                end = html.find("-->", part.start() + 2)
                if end < 0:
                    break  # browsers read the rest of the document as this comment
                pos = end + 3
                continue

            if part.lastgroup == "element":
                style_end = _STYLE_END_RE.search(html, pos)
                if style_end is None:
                    break
                end = style_end.start()
                css = html[pos:end]
                if is_balanced(css):
                    css = collapse(rewrite(css))
                else:
                    warnings.append("Unbalanced braces in a <style> block; left as written")
            else:
                quote = part.group("quote")
                end = html.find(quote, pos)
                if end < 0:
                    break
                css = rewrite(html[pos:end])
                if css != html[pos:end]:
                    css = css.replace(quote, _QUOTE_ENTITIES[quote])
            pieces += (html[done:pos], css)
            done = pos = end

        return "".join(pieces) + html[done:], removed, conversions, warnings

    def _transform_declaration(
        self,
        prop: str,
        value: str,
        important: bool,
        removed: list[str],
        conversions: list[CSSConversion],
    ) -> str | None:
        """Convert or remove one declaration; None when the target clients take it as it is."""
        prop = prop.lower()
        suffix = " !important" if important else ""
        kept: list[str] = []
        changed = False
        for name, val in expand_declaration(prop, value) or [(prop, value)]:
            if should_remove_property(name, val, self._target_clients, self.registry):
                removed.append(f"{name}: {val}")
                changed = True
                continue

            found = get_conversions_for_property(name, val, self._target_clients, self.registry)
            if found:
                conversions.extend(found)
                changed = True
                first = found[0]
                name, val = first.replacement_property, first.replacement_value or val
            kept.append(f"{name}: {val}{suffix}")

        return "; ".join(kept) if changed else None
