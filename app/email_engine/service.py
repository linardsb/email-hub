"""Business logic for email build pipeline.

Orchestrates Maizzle builds by calling the maizzle-builder Node.js sidecar
service via HTTP.
"""

from __future__ import annotations

import time
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from app.ai.shared import sanitize_html_xss
from app.auth.models import User
from app.core.config import get_settings
from app.core.logging import get_logger
from app.core.resilience import CircuitBreaker, CircuitOpenError
from app.email_engine.css_compiler.compiler import resolve_target_clients
from app.email_engine.exceptions import BuildFailedError, BuildServiceUnavailableError
from app.email_engine.models import EmailBuild
from app.email_engine.schemas import (
    BuildRequest,
    BuildResponse,
    CSSCompileResponse,
    CSSConversionSchema,
    DetectedIntentSchema,
    ExtractedEntitySchema,
    PreviewRequest,
    PreviewResponse,
    SchemaInjectResponse,
)
from app.knowledge.ontology.registry import load_ontology

logger = get_logger(__name__)
settings = get_settings()

_maizzle_breaker = CircuitBreaker(name="maizzle", failure_threshold=5, reset_timeout=30.0)


@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=1, max=10),
    retry=retry_if_exception_type((httpx.RequestError, httpx.HTTPStatusError)),
    reraise=True,
)
async def _post_to_builder(payload: dict[str, object]) -> dict[str, Any]:
    """POST to the Maizzle sidecar build endpoint with retry + circuit breaker.

    URL is resolved at call time (not import time) so test monkey-patches of
    `settings.maizzle_builder_url` take effect.
    """
    url = settings.maizzle_builder_url
    async with _maizzle_breaker:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(f"{url}/build", json=payload)
            response.raise_for_status()
            return response.json()  # type: ignore[no-any-return]


class EmailEngineService:
    """Orchestrates email template builds via the Maizzle sidecar."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def build(self, data: BuildRequest, user_id: int) -> BuildResponse:
        """Execute a full email build and persist the result."""
        logger.info(
            "email_engine.build_started", template=data.template_name, project_id=data.project_id
        )
        target_clients = resolve_target_clients(None, load_ontology())

        build = EmailBuild(
            project_id=data.project_id,
            template_name=data.template_name,
            source_html=data.source_html,
            build_config=str(data.config_overrides) if data.config_overrides else None,
            triggered_by_id=user_id,
            is_production=data.is_production,
            status="building",
        )
        self.db.add(build)
        await self.db.commit()
        await self.db.refresh(build)

        passthrough = False
        try:
            compiled, optimization, passthrough = await self._call_builder(
                data.source_html,
                data.config_overrides,
                data.is_production,
                target_clients=target_clients,
            )
            if passthrough:
                compiled = self._passthrough_validation(compiled, target_clients)
            compiled = sanitize_html_xss(compiled)
            if optimization:
                logger.info(
                    "email_engine.css_optimized",
                    removed_count=len(optimization.get("removed_properties", [])),
                    conversion_count=len(optimization.get("conversions", [])),
                )
            if passthrough:
                logger.info("email_engine.build_passthrough", build_id=build.id)
            build.compiled_html = compiled
            build.status = "success"
        except BuildServiceUnavailableError:
            build.status = "failed"
            build.error_message = "Maizzle builder service unavailable"
            raise
        except Exception as exc:
            build.status = "failed"
            build.error_message = "Build failed"
            logger.error(
                "email_engine.build_error",
                build_id=build.id,
                error=str(exc),
                error_type=type(exc).__name__,
                exc_info=True,
            )
            raise BuildFailedError("Email build failed") from exc
        finally:
            await self.db.commit()
            await self.db.refresh(build)

        logger.info("email_engine.build_completed", build_id=build.id, status=build.status)
        response = BuildResponse.model_validate(build)
        response.passthrough = passthrough
        return response

    async def get_build(self, build_id: int, user: User) -> BuildResponse:
        """Get a build by ID. Verifies user has access to the build's project."""
        result = await self.db.execute(select(EmailBuild).where(EmailBuild.id == build_id))
        build = result.scalar_one_or_none()
        if not build:
            raise BuildFailedError(f"Build {build_id} not found")

        from app.projects.service import ProjectService

        project_service = ProjectService(self.db)
        await project_service.verify_project_access(build.project_id, user)

        return BuildResponse.model_validate(build)

    async def preview(self, data: PreviewRequest) -> PreviewResponse:
        """Execute a preview build without persisting."""
        logger.info("email_engine.preview_started")
        target_clients = resolve_target_clients(None, load_ontology())
        start = time.monotonic()
        compiled, _optimization, passthrough = await self._call_builder(
            data.source_html,
            data.config_overrides,
            is_production=False,
            target_clients=target_clients,
        )
        if passthrough:
            compiled = self._passthrough_validation(compiled, target_clients)
        compiled = sanitize_html_xss(compiled)
        elapsed = (time.monotonic() - start) * 1000
        logger.info(
            "email_engine.preview_completed", build_time_ms=elapsed, passthrough=passthrough
        )
        return PreviewResponse(
            compiled_html=compiled, build_time_ms=round(elapsed, 2), passthrough=passthrough
        )

    def compile_css(
        self,
        html: str,
        target_clients: list[str] | None = None,
        css_variables: dict[str, str] | None = None,
    ) -> CSSCompileResponse:
        """Compile and optimize CSS for email clients.

        Synchronous — no DB access, pure CPU transformation.
        """
        from app.email_engine.css_compiler.compiler import CompilationResult, EmailCSSCompiler

        compiler = EmailCSSCompiler(
            target_clients=target_clients,
            css_variables=css_variables,
        )
        result: CompilationResult = compiler.compile(html)

        reduction_pct = (
            round((1 - result.compiled_size / result.original_size) * 100, 1)
            if result.original_size > 0
            else 0.0
        )

        return CSSCompileResponse(
            html=result.html,
            original_size=result.original_size,
            compiled_size=result.compiled_size,
            reduction_pct=reduction_pct,
            removed_properties=result.removed_properties,
            conversions=[
                CSSConversionSchema(
                    original_property=c.original_property,
                    original_value=c.original_value,
                    replacement_property=c.replacement_property,
                    replacement_value=c.replacement_value,
                    reason=c.reason,
                    affected_clients=list(c.affected_clients),
                )
                for c in result.conversions
            ],
            warnings=result.warnings,
            compile_time_ms=result.compile_time_ms,
        )

    def inject_schema(
        self,
        html: str,
        subject: str = "",
    ) -> SchemaInjectResponse:
        """Inject schema.org JSON-LD markup into email HTML.

        Synchronous — no DB access, pure CPU transformation.
        """
        from app.email_engine.schema_markup.classifier import EmailIntentClassifier
        from app.email_engine.schema_markup.injector import SchemaMarkupInjector

        classifier = EmailIntentClassifier()
        intent = classifier.classify(html, subject)

        injector = SchemaMarkupInjector()
        result = injector.inject(html, intent)

        return SchemaInjectResponse(
            html=result.html,
            injected=result.injected,
            intent=DetectedIntentSchema(
                intent_type=result.intent_type,
                confidence=result.confidence,
                entity_count=len(intent.extracted_entities),
            ),
            entities=[
                ExtractedEntitySchema(entity_type=e.entity_type, value=e.value)
                for e in intent.extracted_entities
            ],
            schema_types=result.schema_types,
            validation_errors=list(result.validation_errors),
            inject_time_ms=result.inject_time_ms,
        )

    @staticmethod
    def _passthrough_validation(html: str, target_clients: list[str]) -> str:
        """Run lightweight Python CSS compiler validation on passthrough HTML.

        Defense-in-depth second pass: the sidecar handles the heavy lifting,
        Python catches edge cases the sidecar may miss.
        """
        from app.email_engine.css_compiler.compiler import EmailCSSCompiler

        compiler = EmailCSSCompiler(target_clients=target_clients)
        result = compiler.optimize_css(html)
        logger.info(
            "email_engine.passthrough_validation",
            removed_count=len(result.removed_properties),
            conversion_count=len(result.conversions),
        )
        return result.html

    async def _call_builder(
        self,
        source_html: str,
        config_overrides: dict[str, object] | None,
        is_production: bool,
        target_clients: list[str] | None = None,
    ) -> tuple[str, dict[str, Any] | None, bool]:
        """Call the Maizzle builder sidecar. Returns (html, optimization_metadata, passthrough)."""
        payload: dict[str, object] = {
            "source": source_html,
            "config": config_overrides or {},
            "production": is_production,
        }
        if target_clients:
            payload["target_clients"] = target_clients

        try:
            result = await _post_to_builder(payload)
        except CircuitOpenError as exc:
            raise BuildServiceUnavailableError(
                "Maizzle builder unavailable (circuit open)"
            ) from exc
        except httpx.ConnectError as exc:
            raise BuildServiceUnavailableError("Cannot connect to maizzle-builder service") from exc
        except httpx.HTTPStatusError as exc:
            logger.error(
                "email_engine.builder_http_error",
                status_code=exc.response.status_code,
            )
            raise BuildFailedError("Email build failed") from exc
        return (
            str(result["html"]),
            result.get("optimization"),
            bool(result.get("passthrough", False)),
        )
