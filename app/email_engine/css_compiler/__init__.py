"""Email-specific CSS compiler: edits CSS in place, driven by the ontology."""

from .compiler import CompilationResult, EmailCSSCompiler, OptimizedCSS, resolve_target_clients
from .conversions import CSSConversion
from .shorthand import expand_shorthands

__all__ = [
    "CSSConversion",
    "CompilationResult",
    "EmailCSSCompiler",
    "OptimizedCSS",
    "expand_shorthands",
    "resolve_target_clients",
]
