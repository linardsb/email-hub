"""Service layer for design-to-email HTML conversion (provider-agnostic)."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Literal, cast

import httpx

from app.core.config import get_settings
from app.core.logging import get_logger
from app.design_sync.compatibility import CompatibilityHint, ConverterCompatibility
from app.design_sync.conversion_phases import MatchPhase, RenderPhase
from app.design_sync.exceptions import MjmlCompileError
from app.design_sync.figma.layout_analyzer import (
    DesignLayoutDescription,
    EmailSection,
    EmailSectionType,
)
from app.design_sync.html_formatter import format_email_html
from app.design_sync.mjml_template_engine import (
    build_template_context,
    get_engine,
    inject_section_markers,
    render_shell,
)
from app.design_sync.protocol import (
    DesignFileStructure,
    DesignNode,
    DesignNodeType,
    ExtractedColor,
    ExtractedGradient,
    ExtractedTokens,
    _NodeProps,
)
from app.design_sync.quality_contracts import QualityWarning, run_quality_contracts
from app.design_sync.sanitizers import _has_visible_content, _sanitize_css_value
from app.design_sync.section_cache import (
    SectionCache,
    SectionCacheEntry,
    compute_cache_scope,
    compute_render_key,
    compute_section_hash,
    get_section_cache,
)
from app.design_sync.token_transforms import convert_colors_to_palette, convert_typography
from app.design_sync.tuning import BAND_GROUPING_ABSORB_SPACERS
from app.design_sync.unsubscribe_links import link_unsubscribe_text

if TYPE_CHECKING:
    from app.design_sync.component_matcher import ComponentMatch
    from app.design_sync.component_renderer import RenderedSection
    from app.design_sync.email_design_document import EmailDesignDocument
    from app.projects.design_system import DesignSystem

logger = get_logger(__name__)


EMAIL_SKELETON = """<!DOCTYPE html>
<html lang="en" xmlns:v="urn:schemas-microsoft-com:vml" xmlns:o="urn:schemas-microsoft-com:office:office">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="X-UA-Compatible" content="IE=edge">
<meta name="format-detection" content="telephone=no,date=no,address=no,email=no,url=no">
<meta name="x-apple-disable-message-reformatting">
<!--[if mso]>
<noscript><xml>
<o:OfficeDocumentSettings>
<o:PixelsPerInch>96</o:PixelsPerInch>
</o:OfficeDocumentSettings>
</xml></noscript>
<![endif]-->
{style_block}
</head>
<body role="article" aria-roledescription="email" lang="en" style="margin:0;padding:0;word-spacing:normal;background-color:{bg_color};color:{text_color};font-family:{body_font};text-size-adjust:100%;-webkit-text-size-adjust:100%;-ms-text-size-adjust:100%;">
<!--[if mso]>
<table role="presentation" width="{container_width}" align="center" cellpadding="0" cellspacing="0" border="0" style="border-collapse:collapse;mso-table-lspace:0pt;mso-table-rspace:0pt;"><tr><td>
<![endif]-->
<table role="presentation" width="{container_width}" style="margin:0 auto;max-width:{container_width}px;width:100%;border-collapse:collapse;mso-table-lspace:0pt;mso-table-rspace:0pt;" cellpadding="0" cellspacing="0" border="0">
{sections}
</table>
<!--[if mso]>
</td></tr></table>
<![endif]-->
</body>
</html>"""


# Component-based shell: sections are independent table blocks inside a div,
# NOT <tr> rows in one <table>. Matches the email-shell component pattern.
COMPONENT_SHELL = """\
<!DOCTYPE html>
<html lang="en" xmlns:v="urn:schemas-microsoft-com:vml" xmlns:o="urn:schemas-microsoft-com:office:office">
<head>
<meta charset="utf-8">
<meta name="x-apple-disable-message-reformatting">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="format-detection" content="telephone=no,date=no,address=no,email=no,url=no">
{meta_tags}
<!--[if mso]>
<noscript><xml>
<o:OfficeDocumentSettings>
<o:PixelsPerInch>96</o:PixelsPerInch>
</o:OfficeDocumentSettings>
</xml></noscript>
<style>
td,th,div,p,a,h1,h2,h3,h4,h5,h6 {{font-family: {mso_font}; mso-line-height-rule: exactly;}}
</style>
<![endif]-->
{style_block}
</head>
<body role="article" aria-roledescription="email" lang="en" style="margin:0;padding:0;width:100%;-webkit-text-size-adjust:100%;background-color:{bg_color};font-family:{body_font};">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="border-collapse:collapse;mso-table-lspace:0pt;mso-table-rspace:0pt;">
<tr>
<td align="center" style="font-size:{base_size};font-family:{body_font};">
<!--[if mso]>
<table role="presentation" cellpadding="0" cellspacing="0" width="{container_width}" align="center" style="border-collapse:collapse;mso-table-lspace:0pt;mso-table-rspace:0pt;"><tr><td>
<![endif]-->
<table class="dark-bg" role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="max-width:{container_width}px;border-collapse:collapse;mso-table-lspace:0pt;mso-table-rspace:0pt;background-color:{bg_color};">
<tr>
<td>
{sections}
</td>
</tr>
</table>
<!--[if mso]>
</td></tr></table>
<![endif]-->
</td>
</tr>
</table>
</body>
</html>"""


@dataclass(frozen=True)
class ConversionResult:
    """Result of converting a design tree to email HTML."""

    html: str
    sections_count: int
    warnings: list[str] = field(default_factory=list[str])
    layout: DesignLayoutDescription | None = None
    compatibility_hints: list[CompatibilityHint] = field(default_factory=list[CompatibilityHint])
    images: list[dict[str, str]] = field(default_factory=list[dict[str, str]])
    cache_hit_rate: float | None = None
    quality_warnings: list[QualityWarning] = field(default_factory=list[QualityWarning])
    match_confidences: dict[int, float] = field(default_factory=dict[int, float])
    figma_url: str | None = None
    node_id: str | None = None
    design_tokens_used: dict[str, Any] | None = None
    # Serialized EmailTree when output_format="tree" (Phase 49.8)
    tree: dict[str, Any] | None = None
    # VLM verification loop metadata (Phase 47.5)
    verification_iterations: int = 0
    verification_initial_fidelity: float | None = None
    verification_final_fidelity: float | None = None
    # Figma node id per flat section index: marker ``section_<i>`` in ``html``
    # wraps the section ``section_node_ids[i]`` (CE-1 fidelity gate). Set by the
    # component render path only; other paths leave it empty.
    section_node_ids: tuple[str, ...] = ()
    # Matched component slug per flat section index, parallel to
    # ``section_node_ids`` and set by the component render path only.
    section_templates: tuple[str, ...] = ()


@dataclass(frozen=True)
class MjmlError:
    """Single MJML validation error returned by the sidecar."""

    line: int
    message: str
    tag_name: str


@dataclass(frozen=True)
class MjmlCompileResult:
    """Result of MJML compilation via the Maizzle sidecar."""

    html: str
    errors: list[MjmlError]
    build_time_ms: float
    optimization: dict[str, Any] | None = None


# Backward-compatible alias
PenpotConversionResult = ConversionResult

_DARK_MODE_CLASS_PREFIX = "dm-"


# Inter-section spacer block. Outlook uses a ghost table; modern clients use the div.
def _render_spacer(width: int, h: int, bg: str | None = None) -> str:
    """Render an inter-section spacer.

    When *bg* is a solid band colour (Track G G1, M2) the gap is painted so it
    reads as a continuation of the surrounding band instead of a white slit;
    ``bg=None`` keeps the transparent, body-coloured spacer (byte-identical to
    the pre-M2 output). Mechanism 1 zeroes the phantom inter-band gaps, so this
    only fires on a *genuine* design gap that still sits between two bands. A
    zero-height spacer is never painted ("suppress when the design gap is 0").
    """
    if h <= 0:
        bg = None
    bg_css = f"background-color:{bg};" if bg else ""
    bg_attr = f' bgcolor="{bg}"' if bg else ""
    return (
        "<!--[if mso]>\n"
        f'<table role="presentation" width="{width}" align="center" '
        'cellpadding="0" cellspacing="0" border="0"><tr>'
        f'<td height="{h}"{bg_attr} style="font-size:0;line-height:0;'
        f'mso-line-height-rule:exactly;{bg_css}">&nbsp;</td></tr></table>\n'
        "<![endif]-->\n"
        "<!--[if !mso]><!-->\n"
        f'<div style="height:{h}px;line-height:{h}px;'
        f'font-size:1px;mso-line-height-rule:exactly;{bg_css}">&nbsp;</div>\n'
        "<!--<![endif]-->"
    )


def _paintable_band_bg(section: EmailSection) -> str | None:
    """The section's own solid, non-white band background, or ``None`` (M2).

    A band's continuity colour is its wrapper fill (``container_bg``) or its
    own solid fill (``bg_color``). Pure white is treated as the body colour —
    a spacer against white stays transparent, never painted.
    """
    bg = section.container_bg or section.bg_color
    if not bg or not bg.startswith("#"):
        return None
    normalized = bg.lstrip("#").lower()
    if len(normalized) == 3:
        normalized = "".join(c * 2 for c in normalized)
    if len(normalized) != 6 or any(c not in "0123456789abcdef" for c in normalized):
        return None
    return None if normalized == "ffffff" else bg


def _spacer_band_bg(curr: EmailSection, nxt: EmailSection | None) -> str | None:
    """Colour for the spacer below *curr* (M2).

    Only when BOTH sides are solid coloured bands does the gap inherit the
    following band's bg; between a band and the white body it stays
    transparent so real gaps above/below the email body aren't painted.
    """
    if nxt is None:
        return None
    next_bg = _paintable_band_bg(nxt)
    if next_bg is not None and _paintable_band_bg(curr) is not None:
        return next_bg
    return None


def dark_mode_style_block(
    light_colors: list[ExtractedColor],
    dark_colors: list[ExtractedColor],
) -> str:
    """Generate 3-tier dark mode CSS block.

    Tier 1: meta tags (injected in skeleton <head>)
    Tier 2: @media (prefers-color-scheme: dark) with !important
    Tier 3: [data-ogsc]/[data-ogsb] for Outlook.com
    """
    if not dark_colors:
        return ""

    # Build light→dark mapping by name, sanitize hex for CSS context
    dark_by_name = {c.name.lower(): c for c in dark_colors}
    pairs: list[tuple[str, str]] = []  # (light_name_lower, sanitized_dark_hex)
    for light in light_colors:
        dark = dark_by_name.get(light.name.lower())
        if dark:
            safe_hex = _sanitize_css_value(dark.hex) or dark.hex
            pairs.append((light.name.lower(), safe_hex))

    if not pairs:
        return ""

    lines = ["<style>"]

    # Tier 2: @media prefers-color-scheme
    lines.append("  @media (prefers-color-scheme: dark) {")
    lines.append(f"    body {{ background-color:{pairs[0][1]} !important; }}")
    for i, (name, dark_hex) in enumerate(pairs):
        cls = f"{_DARK_MODE_CLASS_PREFIX}{i}"
        # Background swap
        lines.append(f"    .{cls} {{ background-color:{dark_hex} !important; }}")
        # Text color swap (if it's a text-role color)
        if any(kw in name for kw in ("text", "body", "foreground")):
            lines.append(f"    .{cls}-text {{ color:{dark_hex} !important; }}")
    lines.append("  }")

    # Tier 3: Outlook.com [data-ogsc] (text) / [data-ogsb] (background)
    for i, (name, dark_hex) in enumerate(pairs):
        cls = f"{_DARK_MODE_CLASS_PREFIX}{i}"
        lines.append(f"  [data-ogsb] .{cls} {{ background-color:{dark_hex} !important; }}")
        if any(kw in name for kw in ("text", "body", "foreground")):
            lines.append(f"  [data-ogsc] .{cls}-text {{ color:{dark_hex} !important; }}")
    lines.append("</style>")
    return "\n".join(lines)


def dark_mode_meta_tags() -> str:
    """Return required dark mode meta tags for <head>."""
    return (
        '<meta name="color-scheme" content="light dark">\n'
        '<meta name="supported-color-schemes" content="light dark">'
    )


class DesignConverterService:
    """Orchestrates design tree → email HTML conversion (provider-agnostic)."""

    # ── Document-based entry points (Phase 36.2) ──────────────────────

    def convert_document(
        self,
        document: EmailDesignDocument,
        *,
        target_clients: list[str] | None = None,
        use_components: bool = True,
        image_urls: dict[str, str] | None = None,
        connection_id: str | None = None,
        design_screenshots: dict[str, bytes] | None = None,
        global_design_image: bytes | None = None,
        output_format: Literal["html", "tree"] = "html",
        design_system: DesignSystem | None = None,
    ) -> ConversionResult:
        """Convert an EmailDesignDocument into email HTML.

        Primary entry point for Phase 36+.  The document already contains
        pre-analysed layout and validated tokens, so no tree normalisation
        or layout analysis is performed here.

        Args:
            document: Pre-validated EmailDesignDocument.
            target_clients: Target email clients for compatibility checks.
            use_components: Use component-template rendering if sections exist.
            image_urls: Mapping of node-id → image URL for component matcher.
            connection_id: If set and caching enabled, cache section results.
            design_screenshots: Figma PNG bytes per node-id (async verification only).
            global_design_image: Full-frame PNG for VLM low-confidence fallback context (Phase 50.1).
            output_format: Output format — "html" (legacy) or "tree" (EmailTree bridge).
            design_system: Project DesignSystem for footer legal substitution (G8 / 51.6);
                ``None`` uses the FooterConfig-absent compliance fallback.
        """
        # design_screenshots is accepted but not used in this sync method;
        # callers can pass it through to async verification separately.
        _ = design_screenshots
        from app.design_sync.token_transforms import validate_and_transform

        tokens = document.to_extracted_tokens()
        tokens, token_warnings = validate_and_transform(tokens, target_clients=target_clients)

        warnings: list[str] = [w.message for w in token_warnings]
        layout = document.to_layout_description()
        container_width = document.layout.container_width
        compat = ConverterCompatibility(target_clients=target_clients)

        # 53.3a — dropped effects (shadows/blurs/blends are not reproducible in
        # email HTML, ceiling doc §2) surface as warnings instead of silence.
        for section in layout.sections:
            if section.effects_summary:
                count_str, _, type_csv = section.effects_summary.partition(":")
                logger.info(
                    "design_sync.effects_dropped",
                    node_id=section.node_id,
                    effect_count=count_str,
                    effect_types=type_csv,
                )
                warnings.append(
                    f"Section '{section.node_name or section.node_id}' drops "
                    f"{count_str} visual effect(s) ({type_csv}) not reproducible in email HTML"
                )

        if not layout.sections:
            logger.warning("design_sync.convert_document_no_sections")
            return ConversionResult(html="", sections_count=0, warnings=["No sections found"])

        # Conversion-wide part of every render key (sync/memory-only path);
        # None means caching is off for this conversion.
        cache_scope: str | None = None
        if connection_id and get_settings().design_sync.section_cache_enabled:
            cache_scope = compute_cache_scope(
                tokens, container_width=container_width, target_clients=target_clients
            )

        if use_components:
            return self._convert_with_components(
                _frames=[],
                layout=layout,
                tokens=tokens,
                warnings=warnings,
                compat=compat,
                container_width=container_width,
                image_urls=image_urls,
                connection_id=connection_id,
                cache_scope=cache_scope,
                global_design_image=global_design_image,
                output_format=output_format,
                design_system=design_system,
            )

        # Recursive converter requires full DesignNode frames which the
        # document path doesn't carry.  Fall back to an empty result.
        logger.warning("design_sync.convert_document_no_recursive_fallback")
        return ConversionResult(
            html="",
            sections_count=0,
            warnings=[*warnings, "Recursive converter not available in document path"],
        )

    async def convert_document_mjml(
        self,
        document: EmailDesignDocument,
        *,
        target_clients: list[str] | None = None,
        connection_id: str | None = None,
        design_screenshots: dict[str, bytes] | None = None,
        global_design_image: bytes | None = None,
        image_urls: dict[str, str] | None = None,
    ) -> ConversionResult:
        """Convert an EmailDesignDocument into email HTML via MJML.

        Generates MJML markup from the document's layout, compiles via
        the Maizzle sidecar.  Unlike ``convert_mjml()``, this does NOT
        fall back to the recursive converter on compilation failure —
        callers should use ``convert_mjml()`` (the shim) if they need
        that fallback.

        With ``DESIGN_SYNC__DSL_COMPILER_ENABLED`` and a document that has a
        ``body`` tree, the MJML comes from the DSL compiler instead of the
        templates (CE-19). Only that path reads ``image_urls``.
        """
        from app.design_sync.token_transforms import validate_and_transform

        tokens = document.to_extracted_tokens()
        tokens, token_warnings = validate_and_transform(tokens, target_clients=target_clients)

        warnings: list[str] = [w.message for w in token_warnings]
        layout = document.to_layout_description()
        container_width = document.layout.container_width

        if not layout.sections:
            logger.warning("design_sync.convert_document_mjml_no_sections")
            return ConversionResult(html="", sections_count=0, warnings=["No sections found"])

        if get_settings().design_sync.dsl_compiler_enabled and document.body:
            result = await self._convert_mjml_from_tree(
                document,
                layout=layout,
                tokens=tokens,
                warnings=warnings,
                target_clients=target_clients,
                image_urls=image_urls or {},
            )
        else:
            result = await self._convert_mjml_from_layout(
                layout=layout,
                tokens=tokens,
                warnings=warnings,
                container_width=container_width,
                target_clients=target_clients,
                connection_id=connection_id,
            )
        return await self._apply_verification(
            result,
            design_screenshots or {},
            layout.sections,
            container_width,
            global_design_image=global_design_image,
        )

    # ── VLM verification loop (Phase 47.5) ────────────────────────────

    async def _apply_verification(
        self,
        result: ConversionResult,
        design_screenshots: dict[str, bytes],
        sections: list[EmailSection],
        container_width: int,
        *,
        global_design_image: bytes | None = None,
    ) -> ConversionResult:
        """Run VLM verification loop on conversion result if enabled."""
        ds = get_settings().design_sync
        if not ds.vlm_verify_enabled or not design_screenshots:
            return result

        from app.design_sync.visual_verify import run_verification_loop

        try:
            vr = await run_verification_loop(
                html=result.html,
                design_screenshots=design_screenshots,
                sections=sections,
                max_iterations=ds.vlm_verify_max_iterations,
                render_client=ds.vlm_verify_client,
                viewport_width=container_width,
                global_design_image=global_design_image,
            )
        except Exception:
            logger.warning("design_sync.verification_loop_failed", exc_info=True)
            return result

        return ConversionResult(
            html=vr.final_html,
            sections_count=result.sections_count,
            warnings=result.warnings,
            layout=result.layout,
            compatibility_hints=result.compatibility_hints,
            images=result.images,
            cache_hit_rate=result.cache_hit_rate,
            quality_warnings=result.quality_warnings,
            match_confidences=result.match_confidences,
            figma_url=result.figma_url,
            node_id=result.node_id,
            design_tokens_used=result.design_tokens_used,
            verification_iterations=len(vr.iterations),
            verification_initial_fidelity=vr.initial_fidelity,
            verification_final_fidelity=vr.final_fidelity,
            section_node_ids=result.section_node_ids,
            section_templates=result.section_templates,
        )

    async def _convert_mjml_from_tree(
        self,
        document: EmailDesignDocument,
        *,
        layout: DesignLayoutDescription,
        tokens: ExtractedTokens,
        warnings: list[str],
        target_clients: list[str] | None,
        image_urls: dict[str, str],
    ) -> ConversionResult:
        """Compile the document's DSL tree to MJML, then to HTML via the sidecar (CE-19).

        No section cache: its key covers what the templates render, not the tree.
        """
        from app.design_sync.dsl.compiler import compile_tree

        compiled = compile_tree(document, image_urls=image_urls)
        ctx = build_template_context(tokens, container_width=document.layout.container_width)
        mjml = render_shell(compiled.mjml, ctx, preheader=_preheader_text(layout))
        compile_result = await self.compile_mjml(mjml, target_clients=target_clients)
        warnings.extend(f"{w.code} {w.node_id}: {w.detail}" for w in compiled.warnings)
        warnings.extend(_mjml_issues(compile_result))
        html = link_unsubscribe_text(compile_result.html)
        section_count = len(compiled.section_node_ids)
        logger.info(
            "design_sync.dsl_conversion_completed",
            sections=section_count,
            html_bytes=len(html.encode()),
            build_time_ms=compile_result.build_time_ms,
            errors=len(compile_result.errors),
            warnings=dict(Counter(w.code for w in compiled.warnings)),
        )
        return ConversionResult(
            html=html,
            sections_count=section_count,
            warnings=warnings,
            layout=layout,
            section_node_ids=compiled.section_node_ids,
            quality_warnings=run_quality_contracts(
                html,
                input_section_count=section_count,
                input_button_count=sum(len(s.buttons) for s in layout.sections),
            ),
        )

    async def _convert_mjml_from_layout(
        self,
        *,
        layout: DesignLayoutDescription,
        tokens: ExtractedTokens,
        warnings: list[str],
        container_width: int,
        target_clients: list[str] | None = None,
        connection_id: str | None = None,
    ) -> ConversionResult:
        """Generate MJML from layout via template engine, compile via sidecar.

        When *connection_id* is set and caching is enabled, the full compiled result
        is cached keyed by a composite hash of all section hashes. MJML compilation
        requires the full assembled document, so caching is at conversion level.
        """
        # Check async cache (memory + Redis) for full conversion result
        cache_key: str | None = None
        if connection_id and get_settings().design_sync.section_cache_enabled and layout.sections:
            import hashlib

            section_hashes = [
                compute_section_hash(
                    s, tokens, container_width=container_width, target_clients=target_clients
                )
                for s in layout.sections
            ]
            cache_key = hashlib.sha256(":".join(section_hashes).encode()).hexdigest()
            cache = get_section_cache()
            cached = await cache.get(connection_id, cache_key)
            if cached is not None:
                section_count = sum(
                    1 for s in layout.sections if s.section_type != EmailSectionType.PREHEADER
                )
                logger.info(
                    "design_sync.mjml_conversion_cache_hit",
                    connection_id=connection_id,
                    sections=section_count,
                )
                return ConversionResult(
                    html=link_unsubscribe_text(cached.html),
                    sections_count=section_count,
                    warnings=warnings,
                    layout=layout,
                    cache_hit_rate=1.0,
                )

        engine = get_engine()
        ctx = build_template_context(tokens, container_width=container_width)
        preheader = _preheader_text(layout)
        body_sections = [s for s in layout.sections if s.section_type != EmailSectionType.PREHEADER]
        mjml_str = engine.render_email(
            body_sections,
            ctx,
            preheader=preheader,
        )
        logger.info("design_sync.mjml_template_rendered", sections=len(body_sections))
        compile_result = await self.compile_mjml(mjml_str, target_clients=target_clients)

        warnings.extend(_mjml_issues(compile_result))

        compiled_html = link_unsubscribe_text(inject_section_markers(compile_result.html, layout))

        # Count non-preheader sections for sections_count
        section_count = sum(
            1 for s in layout.sections if s.section_type != EmailSectionType.PREHEADER
        )

        # Store in async cache (memory + Redis)
        if connection_id and cache_key:
            entry = SectionCacheEntry(
                html=compiled_html,
                images=(),
                generated_at=datetime.now(UTC).isoformat(),
            )
            await get_section_cache().set(connection_id, cache_key, entry)

        logger.info(
            "design_sync.mjml_conversion_completed",
            sections=section_count,
            build_time_ms=compile_result.build_time_ms,
            errors=len(compile_result.errors),
        )

        input_button_count = sum(len(s.buttons) for s in layout.sections)
        quality_warnings = run_quality_contracts(
            compiled_html,
            input_section_count=section_count,
            input_button_count=input_button_count,
        )

        return ConversionResult(
            html=compiled_html,
            sections_count=section_count,
            warnings=warnings,
            layout=layout,
            cache_hit_rate=0.0 if connection_id and cache_key else None,
            quality_warnings=quality_warnings,
        )

    def _convert_with_components(
        self,
        *,
        _frames: list[DesignNode],
        layout: DesignLayoutDescription,
        tokens: ExtractedTokens,
        warnings: list[str],
        compat: ConverterCompatibility,
        container_width: int,
        image_urls: dict[str, str] | None = None,
        connection_id: str | None = None,
        cache_scope: str | None = None,
        global_design_image: bytes | None = None,
        output_format: Literal["html", "tree"] = "html",
        design_system: DesignSystem | None = None,
    ) -> ConversionResult:
        """Component-template-based conversion (table-on-table structure).

        Three-phase pipeline: match → render → assemble. The tree-bridge
        (Phase 49.8) takes a short-circuit between match and render when
        ``output_format="tree"`` succeeds; otherwise it falls through.
        """
        match = self._match_phase(
            layout=layout,
            container_width=container_width,
            image_urls=image_urls,
            global_design_image=global_design_image,
            gradients=tokens.gradients,
            design_system=design_system,
        )
        if output_format == "tree" and get_settings().design_sync.tree_bridge_enabled:
            tree_result = self._try_tree_bridge(
                layout=layout, match=match, tokens=tokens, warnings=warnings, compat=compat
            )
            if tree_result is not None:
                return tree_result
        render = self._render_phase(
            match=match,
            tokens=tokens,
            warnings=warnings,
            container_width=container_width,
            connection_id=connection_id,
            cache_scope=cache_scope,
        )
        return self._assemble_phase(
            match=match,
            render=render,
            layout=layout,
            tokens=tokens,
            compat=compat,
            container_width=container_width,
            connection_id=connection_id,
            cache_scope=cache_scope,
        )

    # ── Phase 1: match ────────────────────────────────────────────────

    def _match_phase(
        self,
        *,
        layout: DesignLayoutDescription,
        container_width: int,
        image_urls: dict[str, str] | None,
        global_design_image: bytes | None = None,
        gradients: list[ExtractedGradient] | None = None,
        design_system: DesignSystem | None = None,
    ) -> MatchPhase:
        """Detect repeating sibling groups (Phase 49.1) and match sections to components."""
        from app.design_sync.component_matcher import match_all
        from app.design_sync.sibling_detector import (
            RepeatingGroup,
            detect_repeating_groups,
            group_by_wrapper,
        )

        ds_settings = get_settings().design_sync

        grouped_sections: list[EmailSection | RepeatingGroup] = list(layout.sections)
        if ds_settings.band_grouping_enabled:
            # Phase 53 C1: regroup exploded-wrapper children by their exact
            # parent_wrapper_id band (preferred over similarity re-derivation).
            grouped_sections = group_by_wrapper(
                layout.sections,
                absorb_spacers=BAND_GROUPING_ABSORB_SPACERS,
            )
        elif ds_settings.sibling_detection_enabled:
            grouped_sections = detect_repeating_groups(
                layout.sections,
                min_group_size=ds_settings.sibling_min_group,
                similarity_threshold=ds_settings.sibling_similarity_threshold,
            )

        flat_sections: list[EmailSection] = []
        group_map: dict[int, RepeatingGroup] = {}
        for item in grouped_sections:
            if isinstance(item, RepeatingGroup):
                for section in item.sections:
                    group_map[len(flat_sections)] = item
                    flat_sections.append(section)
            else:
                flat_sections.append(item)

        matches = match_all(
            flat_sections,
            container_width=container_width,
            image_urls=image_urls,
            global_design_image=global_design_image,
            gradients=gradients,
            design_system=design_system,
        )
        return MatchPhase(
            matches=matches,
            grouped_sections=grouped_sections,
            group_map=group_map,
        )

    # ── Tree-bridge short-circuit (Phase 49.8) ────────────────────────

    def _try_tree_bridge(
        self,
        *,
        layout: DesignLayoutDescription,
        match: MatchPhase,
        tokens: ExtractedTokens,
        warnings: list[str],
        compat: ConverterCompatibility,
    ) -> ConversionResult | None:
        """Compile via the tree bridge. Returns None on failure → fall through to legacy."""
        from app.design_sync.tree_bridge import build_email_tree

        sibling_enabled = get_settings().design_sync.sibling_detection_enabled
        email_tree = build_email_tree(
            layout=layout,
            matches=match.matches,
            tokens=tokens,
            groups=match.grouped_sections if sibling_enabled else None,
            group_map=match.group_map if sibling_enabled else None,
        )

        tree_html: str = ""
        try:
            from app.components.tree_compiler import TreeCompiler

            compiler = TreeCompiler()
            compiled = compiler.compile(email_tree)
            tree_html = compiled.html
        except Exception as exc:
            # Upgrade to ERROR when the tree path was explicitly requested —
            # a silent WARN hid Phase 49.8 being dead-on-arrival.
            logger.error(
                "tree_bridge.compile_fallback",
                msg="TreeCompiler failed, falling through to legacy renderer",
                exc_type=type(exc).__name__,
                exc_detail=str(exc),
                exc_info=True,
            )

        if not tree_html:
            return None
        tree_html = link_unsubscribe_text(tree_html)

        match_confidences = {m.section_idx: m.confidence for m in match.matches}
        input_button_count = sum(len(s.buttons) for s in layout.sections)
        quality_warnings = run_quality_contracts(
            tree_html,
            input_section_count=len(match.matches),
            input_button_count=input_button_count,
        )
        return ConversionResult(
            html=tree_html,
            sections_count=len(email_tree.sections),
            warnings=warnings,
            layout=layout,
            compatibility_hints=compat.hints,
            images=[],
            quality_warnings=quality_warnings,
            match_confidences=match_confidences,
            tree=email_tree.model_dump(mode="json"),
        )

    # ── Phase 2: render ───────────────────────────────────────────────

    @staticmethod
    def _lookup_section_cache(
        cache: SectionCache | None,
        connection_id: str | None,
        cache_scope: str | None,
        *parts: object,
    ) -> tuple[str | None, SectionCacheEntry | None]:
        """Key one render unit on what it renders and look it up; (None, None) when off."""
        if cache is None or connection_id is None or cache_scope is None:
            return None, None
        key = compute_render_key(cache_scope, *parts)
        return key, cache.get_sync(connection_id, key)

    @staticmethod
    def _store_section_cache(
        cache: SectionCache | None,
        connection_id: str | None,
        section_hash: str | None,
        html: str,
        images: list[dict[str, str]],
    ) -> None:
        """Persist a rendered unit into the section cache when caching is active."""
        if cache is None or connection_id is None or section_hash is None:
            return
        entry = SectionCacheEntry(
            html=html,
            images=tuple(images),
            generated_at=datetime.now(UTC).isoformat(),
        )
        cache.set_sync(connection_id, section_hash, entry)

    def _render_phase(
        self,
        *,
        match: MatchPhase,
        tokens: ExtractedTokens,
        warnings: list[str],
        container_width: int,
        connection_id: str | None,
        cache_scope: str | None,
    ) -> RenderPhase:
        """Render each match (cache-aware), then run bgcolor propagation (Phase 41.2)."""
        from app.design_sync.component_renderer import ComponentRenderer

        ds_settings = get_settings().design_sync

        cache: SectionCache | None = get_section_cache() if connection_id and cache_scope else None

        hit_count = 0
        miss_count = 0
        section_parts: list[str] = []
        all_images: list[dict[str, str]] = []
        custom_gen_count = 0
        custom_gen_enabled = (
            ds_settings.custom_component_enabled and ds_settings.custom_component_max_per_email > 0
        )
        rendered_group_ids: set[int] = set()
        rendered_peel_rows: set[str] = set()

        renderer = ComponentRenderer(container_width=container_width)
        renderer.load()

        for flat_idx, m in enumerate(match.matches):
            group = match.group_map.get(flat_idx)
            if group is not None:
                if id(group) in rendered_group_ids:
                    continue
                rendered_group_ids.add(id(group))

                group_matches: list[ComponentMatch] = [
                    inner
                    for inner_idx, inner in enumerate(match.matches)
                    if match.group_map.get(inner_idx) is group
                ]
                group_key, group_cached = self._lookup_section_cache(
                    cache, connection_id, cache_scope, group, group_matches
                )
                if group_cached is not None:
                    section_parts.append(group_cached.html)
                    all_images.extend(group_cached.images)
                    hit_count += len(group_matches)
                    continue

                rendered_group = renderer.render_repeating_group(group, group_matches)
                section_parts.append(rendered_group.html)
                all_images.extend(rendered_group.images)
                miss_count += len(group_matches)
                self._store_section_cache(
                    cache, connection_id, group_key, rendered_group.html, rendered_group.images
                )
                continue

            # Phase 53 D3 follow-up — peeled same-row siblings compose into one
            # horizontal row (they each still count as a section; the A2 gate
            # reads grouped_sections, which this does not touch).
            peel_row_id = m.section.peel_row_id
            if peel_row_id is not None:
                if peel_row_id in rendered_peel_rows:
                    continue
                rendered_peel_rows.add(peel_row_id)
                row_matches = [mm for mm in match.matches if mm.section.peel_row_id == peel_row_id]
                if len(row_matches) > 1:
                    # Left-to-right by design x — the global y-sort can flip
                    # near-equal-y siblings.
                    row_matches.sort(
                        key=lambda mm: (
                            mm.section.x_position if mm.section.x_position is not None else 0.0
                        )
                    )
                    # The composed row is keyed on all members in x order. The
                    # spacer is not part of the stored html, so re-append it.
                    row_key, row_cached = self._lookup_section_cache(
                        cache, connection_id, cache_scope, row_matches
                    )
                    if row_cached is not None:
                        section_parts.append(row_cached.html)
                        all_images.extend(row_cached.images)
                        hit_count += len(row_matches)
                        cached_spacing = row_matches[-1].spacing_after
                        if cached_spacing and cached_spacing > 0:
                            section_parts.append(
                                _render_spacer(container_width, int(cached_spacing))
                            )
                        continue
                    row_rendered = [renderer.render_section(mm) for mm in row_matches]
                    row = renderer.render_peel_row([mm.section for mm in row_matches], row_rendered)
                    section_parts.append(row.html)
                    all_images.extend(row.images)
                    miss_count += len(row_matches)
                    self._store_section_cache(cache, connection_id, row_key, row.html, row.images)
                    last_spacing = row_matches[-1].spacing_after
                    if last_spacing and last_spacing > 0:
                        section_parts.append(_render_spacer(container_width, int(last_spacing)))
                    continue
                # Singleton row id (defensive — stamping requires >1 member):
                # fall through to the solo render below.

            solo_key, cached_entry = self._lookup_section_cache(
                cache, connection_id, cache_scope, m
            )
            if cached_entry is not None:
                section_parts.append(cached_entry.html)
                all_images.extend(cached_entry.images)
                hit_count += 1
            else:
                rendered: RenderedSection | None = None
                if (
                    custom_gen_enabled
                    and m.confidence < ds_settings.custom_component_confidence_threshold
                    and custom_gen_count < ds_settings.custom_component_max_per_email
                ):
                    rendered = self._try_custom_generate(m, tokens)
                    if rendered is not None:
                        custom_gen_count += 1
                        warnings.append(
                            f"Section {m.section_idx}: custom-generated "
                            f"(confidence={m.confidence:.2f})"
                        )
                if rendered is None:
                    rendered = renderer.render_section(m)

                section_parts.append(rendered.html)
                all_images.extend(rendered.images)
                miss_count += 1
                self._store_section_cache(
                    cache, connection_id, solo_key, rendered.html, rendered.images
                )

            if m.spacing_after and m.spacing_after > 0:
                spacer_h = int(m.spacing_after)
                next_section = (
                    match.matches[flat_idx + 1].section
                    if flat_idx + 1 < len(match.matches)
                    else None
                )
                # _render_spacer suppresses the paint when spacer_h floors to 0.
                spacer_bg = _spacer_band_bg(m.section, next_section)
                section_parts.append(_render_spacer(container_width, spacer_h, spacer_bg))

        if get_settings().design_sync.bgcolor_propagation_enabled:
            from app.design_sync.bgcolor_propagator import propagate_adjacent_bgcolor

            section_parts = propagate_adjacent_bgcolor(
                match.matches, section_parts, connection_id=connection_id
            )

        return RenderPhase(
            section_parts=section_parts,
            images=all_images,
            hit_count=hit_count,
            miss_count=miss_count,
            warnings=warnings,
        )

    # ── Phase 3: assemble ─────────────────────────────────────────────

    def _assemble_phase(
        self,
        *,
        match: MatchPhase,
        render: RenderPhase,
        layout: DesignLayoutDescription,
        tokens: ExtractedTokens,
        compat: ConverterCompatibility,
        container_width: int,
        connection_id: str | None,
        cache_scope: str | None,
    ) -> ConversionResult:
        """Build the final HTML shell, run quality contracts, emit cache stats."""
        from app.design_sync.component_renderer import keep_unfilled_labels_readable

        sections_html = "\n".join(render.section_parts)

        palette = convert_colors_to_palette(tokens.colors)
        typography = convert_typography(tokens.typography)
        bg_color = _sanitize_css_value(palette.background) or "#ffffff"
        safe_body_font = _sanitize_css_value(typography.body_font)
        safe_mso_font = _sanitize_css_value(typography.heading_font) or '"Segoe UI", sans-serif'

        style_block = self._build_component_style_block(
            safe_body_font or "Arial, Helvetica, sans-serif",
            tokens,
        )

        meta_tags = dark_mode_meta_tags() if tokens.dark_colors else ""
        if compat.has_targets:
            compat.check_and_warn("max-width", context="Email wrapper div")

        result_html = COMPONENT_SHELL.format(
            meta_tags=meta_tags,
            style_block=style_block,
            mso_font=safe_mso_font,
            bg_color=bg_color,
            body_font=safe_body_font or "Arial, Helvetica, sans-serif",
            base_size=typography.base_size or "16px",
            container_width=container_width,
            sections=sections_html,
        )
        result_html = keep_unfilled_labels_readable(result_html, style_block)
        result_html = link_unsubscribe_text(format_email_html(result_html))

        total = render.hit_count + render.miss_count
        cache_hit_rate: float | None = None
        if total > 0 and connection_id and cache_scope:
            cache_hit_rate = render.hit_count / total
            logger.info(
                "design_sync.conversion_cache_stats",
                connection_id=connection_id,
                hit_count=render.hit_count,
                miss_count=render.miss_count,
                hit_rate=round(cache_hit_rate, 2),
            )

        # Phase 53 C1: when band grouping is on, report the band count — one per
        # solo section, one per wrapper band — instead of the flat match count,
        # so the ladder reflects bands. ``grouped_sections`` excludes injected
        # spacing parts; ``section_parts`` would over-count them. Gated to keep
        # the spike isolated from existing baselines.
        rendered_count = (
            len(match.grouped_sections)
            if get_settings().design_sync.band_grouping_enabled
            else len(match.matches)
        )

        logger.info(
            "design_sync.component_converter_result",
            sections_count=rendered_count,
            warnings_count=len(render.warnings),
        )

        match_confidences = {m.section_idx: m.confidence for m in match.matches}
        input_button_count = sum(len(s.buttons) for s in layout.sections)
        quality_warnings = run_quality_contracts(
            result_html,
            input_section_count=rendered_count,
            input_button_count=input_button_count,
        )

        return ConversionResult(
            html=result_html,
            sections_count=rendered_count,
            warnings=render.warnings,
            layout=layout,
            compatibility_hints=compat.hints,
            images=render.images,
            cache_hit_rate=cache_hit_rate,
            quality_warnings=quality_warnings,
            match_confidences=match_confidences,
            section_node_ids=tuple(m.section.node_id for m in match.matches),
            section_templates=tuple(m.component_slug for m in match.matches),
        )

    @staticmethod
    def _try_custom_generate(
        match: ComponentMatch,
        tokens: ExtractedTokens,
    ) -> RenderedSection | None:
        """Attempt custom component generation via Scaffolder (sync bridge).

        Returns a ``RenderedSection`` on success, or ``None`` to fall back
        to template rendering.
        """
        import asyncio
        import concurrent.futures

        from app.design_sync.component_renderer import RenderedSection

        try:
            from app.design_sync.custom_component_generator import (
                generate_custom_component,
            )

            # Bridge async generator into sync context via a dedicated thread
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                html = pool.submit(
                    asyncio.run,
                    generate_custom_component(match.section, tokens),
                ).result(timeout=60)

            return RenderedSection(
                html=html,
                component_slug="custom-generated",
                section_idx=match.section_idx,
            )
        except Exception:
            logger.warning(
                "design_sync.custom_component_failed",
                section_idx=match.section_idx,
                exc_info=True,
            )
            return None

    @staticmethod
    def _build_component_style_block(body_font: str, tokens: ExtractedTokens) -> str:
        """Build <style> block for component-based shell with responsive utilities."""
        lines = [
            "<style>",
            "  :root {",
            "    color-scheme: light dark;",
            "    supported-color-schemes: light dark;",
            "  }",
            f"  body {{ font-family: {body_font}; margin: 0; padding: 0;"
            " width: 100%; -webkit-text-size-adjust: 100%; }",
            "  img { border: 0; outline: none; text-decoration: none;"
            " -ms-interpolation-mode: bicubic; }",
            "  table { border-collapse: collapse; mso-table-lspace: 0pt; mso-table-rspace: 0pt; }",
            "  @media only screen and (max-width: 599px) {",
            "    .column { display: block !important; max-width: 100% !important;"
            " width: 100% !important; }",
            "    .bannerimg { width: 100% !important; height: auto !important; }",
            "    .wf { width: 100% !important; }",
            "    .hide { display: none !important; max-height: 0 !important;"
            " overflow: hidden !important; mso-hide: all !important; }",
            "    .db { display: block !important; }",
            "  }",
        ]

        # Component dark mode classes (from email-shell seed)
        lines.extend(
            [
                "  @media (prefers-color-scheme: dark) {",
                "    .dark-bg { background-color: #1a1a2e !important; }",
                "    .dark-text, .dark-text > .text-run,",
                "    .dark-text > [data-slot] > .text-run { color: #e0e0e0 !important; }",
                "    .header-bg, .footer-bg, .navbar-bg, .logoheader-bg,",
                "    .preheader-bg, .col2-bg, .col3-bg, .col4-bg,",
                "    .revcol-bg, .social-bg, .textblock-bg,",
                "    .artcard-bg { background-color: #1a1a2e !important; }",
                "    .product-card { background-color: #2d2d44 !important; }",
                "    .header-link, .navbar-link, .preheader-link,",
                "    .footer-link { color: #8ecae6 !important; }",
                "    .footer-text, .footer-text > .text-run,",
                "    .social-label, .social-label > .text-run,",
                "    .imgblock-caption, .imgblock-caption > .text-run { color: #b0b0b0 !important; }",
                "    .product-desc, .product-desc > .text-run { color: #b0b0b0 !important; }",
                "    .textblock-heading, .textblock-heading > .text-run,",
                "    .artcard-heading, .artcard-heading > .text-run,",
                "    .product-title, .product-title > .text-run,",
                "    .hero-title, .hero-title > .text-run { color: #e0e0e0 !important; }",
                "    .textblock-body, .textblock-body > .text-run,",
                "    .artcard-body, .artcard-body > .text-run,",
                "    .hero-subtitle, .hero-subtitle > .text-run { color: #cccccc !important; }",
                "    .unsub-link { color: inherit !important; }",
                "    .product-price { color: #8ecae6 !important; }",
                "    .cta-btn { background-color: #4895ef !important; }",
                "    .cta-btn a { color: #ffffff !important; }",
                "    .cta-ghost { border-color: #8ecae6 !important; }",
                "    .cta-ghost a { color: #8ecae6 !important; }",
                "    .hero-overlay { background-color: rgba(0,0,0,0.7) !important; }",
                "    .divider-line { border-top-color: #444466 !important; }",
                "  }",
                "  [data-ogsc] .dark-bg { background-color: #1a1a2e !important; }",
                "  [data-ogsb] .dark-text, [data-ogsb] .dark-text > .text-run,",
                "  [data-ogsb] .dark-text > [data-slot] > .text-run { color: #e0e0e0 !important; }",
                "  [data-ogsc] .header-bg, [data-ogsc] .footer-bg, [data-ogsc] .navbar-bg,",
                "  [data-ogsc] .logoheader-bg, [data-ogsc] .preheader-bg,",
                "  [data-ogsc] .col2-bg, [data-ogsc] .col3-bg, [data-ogsc] .col4-bg,",
                "  [data-ogsc] .revcol-bg, [data-ogsc] .social-bg,",
                "  [data-ogsc] .textblock-bg,"
                " [data-ogsc] .artcard-bg { background-color: #1a1a2e !important; }",
                "  [data-ogsc] .product-card { background-color: #2d2d44 !important; }",
                "  [data-ogsc] .header-link, [data-ogsc] .navbar-link,",
                "  [data-ogsc] .preheader-link,"
                " [data-ogsc] .footer-link { color: #8ecae6 !important; }",
                "  [data-ogsc] .footer-text, [data-ogsc] .footer-text > .text-run,",
                "  [data-ogsc] .social-label, [data-ogsc] .social-label > .text-run,",
                "  [data-ogsc] .imgblock-caption,"
                " [data-ogsc] .imgblock-caption > .text-run { color: #b0b0b0 !important; }",
                "  [data-ogsc] .textblock-heading, [data-ogsc] .textblock-heading > .text-run,",
                "  [data-ogsc] .artcard-heading, [data-ogsc] .artcard-heading > .text-run,",
                "  [data-ogsc] .product-title, [data-ogsc] .product-title > .text-run,",
                "  [data-ogsc] .hero-title,"
                " [data-ogsc] .hero-title > .text-run { color: #e0e0e0 !important; }",
                "  [data-ogsb] .textblock-body, [data-ogsb] .textblock-body > .text-run,",
                "  [data-ogsb] .artcard-body, [data-ogsb] .artcard-body > .text-run,",
                "  [data-ogsc] .hero-subtitle,"
                " [data-ogsc] .hero-subtitle > .text-run { color: #cccccc !important; }",
                "  [data-ogsc] .unsub-link, [data-ogsb] .unsub-link { color: inherit !important; }",
                "  [data-ogsc] .product-price { color: #8ecae6 !important; }",
                "  [data-ogsc] .cta-btn { background-color: #4895ef !important; }",
                "  [data-ogsc] .cta-ghost { border-color: #8ecae6 !important; }",
                "  [data-ogsc] .divider-line { border-top-color: #444466 !important; }",
            ]
        )

        # Token-derived dark mode (additional per-project dark colors)
        if tokens.dark_colors:
            dark_css = dark_mode_style_block(tokens.colors, tokens.dark_colors)
            if dark_css:
                # Strip outer <style></style> tags — we'll close ours
                inner = dark_css.replace("<style>", "").replace("</style>", "").strip()
                if inner:
                    lines.append(f"  {inner}")

        lines.append("</style>")
        return "\n".join(lines)

    def _collect_frames(
        self,
        structure: DesignFileStructure,
        selected_nodes: list[str] | None,
    ) -> list[DesignNode]:
        """Walk pages and collect top-level FRAME/COMPONENT/INSTANCE nodes."""
        frames: list[DesignNode] = []
        frame_types = {DesignNodeType.FRAME, DesignNodeType.COMPONENT, DesignNodeType.INSTANCE}

        for page in structure.pages:
            for child in page.children:
                if child.type in frame_types and (
                    selected_nodes is None or child.id in selected_nodes
                ):
                    # B3: Skip top-level frames with no visible content
                    if not _has_visible_content(child):
                        continue
                    frames.append(child)
        return frames

    def _collect_vector_warnings(self, node: DesignNode, warnings: list[str]) -> None:
        """Recursively collect warnings for VECTOR nodes that will be stripped."""
        if node.type == DesignNodeType.VECTOR:
            warnings.append(
                f"SVG/vector node '{node.name}' (id={node.id}) stripped — not email-safe"
            )
        for child in node.children:
            self._collect_vector_warnings(child, warnings)

    def _build_props_map_from_nodes(self, frames: list[DesignNode]) -> dict[str, _NodeProps]:
        """Build props_map from DesignNode fields (provider-agnostic)."""
        props: dict[str, _NodeProps] = {}

        def _walk(node: DesignNode) -> None:
            has_data = bool(
                node.fill_color
                or node.font_family
                or node.font_size
                or node.font_weight
                or node.padding_top
                or node.padding_right
                or node.padding_bottom
                or node.padding_left
                or node.layout_mode
                or node.item_spacing
                or node.counter_axis_spacing
                or node.line_height_px
                or node.letter_spacing_px
                or node.text_transform
                or node.text_decoration
            )
            if has_data:
                props[node.id] = _NodeProps(
                    bg_color=node.fill_color,
                    font_family=node.font_family,
                    font_size=node.font_size,
                    font_weight=str(node.font_weight) if node.font_weight else None,
                    padding_top=node.padding_top if node.padding_top is not None else 0,
                    padding_right=node.padding_right if node.padding_right is not None else 0,
                    padding_bottom=node.padding_bottom if node.padding_bottom is not None else 0,
                    padding_left=node.padding_left if node.padding_left is not None else 0,
                    layout_direction=(
                        "row"
                        if node.layout_mode == "HORIZONTAL"
                        else "column"
                        if node.layout_mode == "VERTICAL"
                        else None
                    ),
                    item_spacing=node.item_spacing if node.item_spacing is not None else 0,
                    counter_axis_spacing=node.counter_axis_spacing
                    if node.counter_axis_spacing is not None
                    else 0,
                    line_height_px=node.line_height_px,
                    letter_spacing_px=node.letter_spacing_px,
                    text_transform=node.text_transform,
                    text_decoration=node.text_decoration,
                )
            for child in node.children:
                _walk(child)

        for frame in frames:
            _walk(frame)
        return props

    def _build_props_map(self, file_data: dict[str, Any]) -> dict[str, _NodeProps]:
        """Extract visual properties from raw Penpot objects."""
        props: dict[str, _NodeProps] = {}
        data_dict = cast(dict[str, Any], file_data.get("data", {}))
        pages_index = cast(dict[str, Any], data_dict.get("pages-index", {}))
        for page_data_raw in pages_index.values():
            if not isinstance(page_data_raw, dict):
                continue
            page_data = cast(dict[str, Any], page_data_raw)
            objects = cast(dict[str, Any], page_data.get("objects", {}))
            for obj_id, obj_raw in objects.items():
                if not isinstance(obj_raw, dict):
                    continue
                obj = cast(dict[str, Any], obj_raw)
                bg = self._extract_bg(obj)
                font = obj.get("font-family")
                size = obj.get("font-size")
                weight = str(obj.get("font-weight", "")) or None
                padding_raw = obj.get("layout-padding", {})
                padding: dict[str, Any] = (
                    cast(dict[str, Any], padding_raw) if isinstance(padding_raw, dict) else {}
                )
                layout_gap_raw = obj.get("layout-gap")
                layout_gap: dict[str, Any] = (
                    cast(dict[str, Any], layout_gap_raw) if isinstance(layout_gap_raw, dict) else {}
                )
                props[str(obj_id)] = _NodeProps(
                    bg_color=bg,
                    font_family=str(font) if font else None,
                    font_size=float(size) if size else None,
                    font_weight=weight,
                    padding_top=float(padding.get("p1", 0)),
                    padding_right=float(padding.get("p2", 0)),
                    padding_bottom=float(padding.get("p3", 0)),
                    padding_left=float(padding.get("p4", 0)),
                    layout_direction=str(obj.get("layout-flex-dir"))
                    if obj.get("layout-flex-dir")
                    else None,
                    item_spacing=float(layout_gap.get("row-gap", 0)) if layout_gap else 0,
                    counter_axis_spacing=float(layout_gap.get("column-gap", 0))
                    if layout_gap
                    else 0,
                )
        return props

    async def compile_mjml(
        self,
        mjml: str,
        *,
        target_clients: list[str] | None = None,
    ) -> MjmlCompileResult:
        """Compile MJML markup to email HTML via the Maizzle sidecar."""
        url = get_settings().maizzle_builder_url
        payload: dict[str, object] = {"mjml": mjml}
        if target_clients:
            payload["target_clients"] = target_clients

        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.post(f"{url}/compile-mjml", json=payload)
                response.raise_for_status()
                data = response.json()

                errors = [
                    MjmlError(
                        line=e.get("line", 0),
                        message=e.get("message", ""),
                        tag_name=e.get("tagName", ""),
                    )
                    for e in data.get("errors", [])
                ]
                return MjmlCompileResult(
                    html=str(data["html"]),
                    errors=errors,
                    build_time_ms=float(data.get("build_time_ms", 0)),
                    optimization=data.get("optimization"),
                )
        except httpx.ConnectError as exc:
            logger.error("design_sync.mjml_compile_unavailable", error=str(exc))
            raise MjmlCompileError("Cannot connect to maizzle-builder service") from exc
        except httpx.HTTPStatusError as exc:
            logger.error(
                "design_sync.mjml_compile_error",
                status_code=exc.response.status_code,
            )
            raise MjmlCompileError("MJML compilation failed") from exc
        except ValueError as exc:
            logger.error("design_sync.mjml_compile_invalid_response", error=str(exc))
            raise MjmlCompileError("Invalid response from maizzle-builder service") from exc

    @staticmethod
    def _extract_bg(obj: dict[str, Any]) -> str | None:
        """Extract first solid fill color from Penpot fills array."""
        fills_raw = obj.get("fills", [])
        if not isinstance(fills_raw, list):
            return None
        for fill_raw in cast(list[Any], fills_raw):  # type: ignore[redundant-cast]
            if isinstance(fill_raw, dict):
                fill = cast(dict[str, Any], fill_raw)
                if fill.get("fill-color"):
                    return str(fill["fill-color"])
        return None


def _preheader_text(layout: DesignLayoutDescription) -> str:
    """The first preheader section's text, or an empty string."""
    for section in layout.sections:
        if section.section_type == EmailSectionType.PREHEADER and section.texts:
            return section.texts[0].content
    return ""


def _mjml_issues(result: MjmlCompileResult) -> list[str]:
    """The sidecar's validation errors as one warning, or none."""
    if not result.errors:
        return []
    first = "; ".join(e.message for e in result.errors[:3])
    return [f"MJML had {len(result.errors)} validation issues: {first}"]


# Backward-compatible alias
PenpotConverterService = DesignConverterService


def build_component_style_block(body_font: str, tokens: ExtractedTokens) -> str:
    """Build <style> block for component-based shell.

    Public module-level wrapper around the static method for external callers
    (e.g. diagnostic runner).
    """
    return DesignConverterService._build_component_style_block(body_font, tokens)


async def enhance_layout_with_ai(
    layout: DesignLayoutDescription,
) -> DesignLayoutDescription:
    """Post-process layout analysis with AI classification and content role detection.

    Called after sync analyze_layout() by async service layers.
    Skipped entirely when DESIGN_SYNC__AI_LAYOUT_ENABLED is False.

    Returns a new DesignLayoutDescription with enhanced sections.
    """
    settings = get_settings()
    if not settings.design_sync.ai_layout_enabled:
        return layout

    if not layout.sections:
        return layout

    sections = list(layout.sections)

    # 1. AI classification for UNKNOWN sections
    unknown_sections = [s for s in sections if s.section_type == EmailSectionType.UNKNOWN]
    if unknown_sections:
        from app.design_sync.ai_layout_classifier import classify_sections_batch

        all_types = [s.section_type.value for s in sections]
        all_ids = [s.node_id for s in sections]
        classifications = await classify_sections_batch(
            unknown_sections,
            all_section_types=all_types,
            all_node_ids=all_ids,
        )

        # Build lookup: node_id -> classification
        classification_map = {
            s.node_id: c for s, c in zip(unknown_sections, classifications, strict=True)
        }

        # Replace sections with AI-classified versions
        new_sections: list[EmailSection] = []
        for s in sections:
            if s.node_id in classification_map:
                c = classification_map[s.node_id]
                try:
                    new_type = EmailSectionType(c.section_type)
                except ValueError:
                    new_type = EmailSectionType.UNKNOWN
                new_sections.append(
                    replace(
                        s,
                        section_type=new_type,
                        classification_confidence=c.confidence,
                    )
                )
            else:
                new_sections.append(s)
        sections = new_sections

    # 2. Content role detection
    from app.design_sync.ai_content_detector import detect_content_roles

    annotations = await detect_content_roles(sections)

    # Merge annotations into sections
    role_map = {a.section_node_id: a.roles for a in annotations}
    enhanced: list[EmailSection] = []
    for s in sections:
        roles = role_map.get(s.node_id, ())
        if roles:
            enhanced.append(replace(s, content_roles=roles))
        else:
            enhanced.append(s)

    return replace(layout, sections=enhanced)
