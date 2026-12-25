"""Cascading auto-repair pipeline — deterministic stages, zero LLM calls."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Protocol

from app.core.logging import get_logger

if TYPE_CHECKING:
    from app.projects.design_system import DesignSystem

logger = get_logger(__name__)


@dataclass
class RepairResult:
    """Aggregated output from one or more repair stages."""

    html: str
    repairs_applied: list[str] = field(default_factory=lambda: list[str]())
    warnings: list[str] = field(default_factory=lambda: list[str]())


class RepairStage(Protocol):
    """A single deterministic repair stage — pure function, no LLM."""

    @property
    def name(self) -> str: ...

    def repair(self, html: str) -> RepairResult: ...


def _keeps_input(before: str, after: str) -> bool:
    """True when every character of ``before`` is in ``after``, in the same order."""
    rest = iter(after)
    return all(char in rest for char in before)


class RepairPipeline:
    """Runs the repair stages in sequence. Each receives previous stage's output.

    Stage errors are caught, logged, and added to warnings — never crash the pipeline.

    ``insert_only`` is for HTML that is not ours. Every character of the input is still in the
    output, in the same order: ``SizeRepair`` and ``DarkModeRepair`` are left out, and a stage that would remove something
    is rolled back and named in the warnings.
    """

    def __init__(
        self,
        stages: list[RepairStage] | None = None,
        design_system: DesignSystem | None = None,
        *,
        insert_only: bool = False,
    ) -> None:
        self._insert_only = insert_only
        self._stages = (
            stages
            if stages is not None
            else self._default_stages(design_system, insert_only=insert_only)
        )

    def run(self, html: str) -> RepairResult:
        """Run all stages sequentially. Return final HTML + all repairs + warnings."""
        all_repairs: list[str] = []
        all_warnings: list[str] = []
        current = html

        for stage in self._stages:
            snapshot = current
            try:
                result = stage.repair(current)
                all_warnings.extend(result.warnings)
                if self._insert_only and not _keeps_input(snapshot, result.html):
                    reason = "would remove input markup"
                    logger.warning(
                        "repair.stage_rolled_back",
                        stage=stage.name,
                        error=reason,
                    )
                    all_warnings.append(f"{stage.name}: rolled back ({reason})")
                    continue
                current = result.html
                all_repairs.extend(result.repairs_applied)
                if result.repairs_applied:
                    logger.info(
                        "repair.stage_applied",
                        stage=stage.name,
                        count=len(result.repairs_applied),
                        repairs=result.repairs_applied,
                    )
            except Exception as e:
                current = snapshot
                logger.warning(
                    "repair.stage_rolled_back",
                    stage=stage.name,
                    error=str(e),
                )
                all_warnings.append(f"{stage.name}: rolled back ({e})")

        return RepairResult(
            html=current,
            repairs_applied=all_repairs,
            warnings=all_warnings,
        )

    @staticmethod
    def _default_stages(
        design_system: DesignSystem | None = None, *, insert_only: bool = False
    ) -> list[RepairStage]:
        from app.qa_engine.repair.accessibility import AccessibilityRepair
        from app.qa_engine.repair.brand import BrandRepair
        from app.qa_engine.repair.dark_mode import DarkModeRepair
        from app.qa_engine.repair.links import LinkRepair
        from app.qa_engine.repair.mso import MSORepair
        from app.qa_engine.repair.personalisation import PersonalisationRepair
        from app.qa_engine.repair.size import SizeRepair
        from app.qa_engine.repair.structure import StructureRepair

        stages: list[RepairStage] = [
            StructureRepair(),
            MSORepair(),
            DarkModeRepair(),
            AccessibilityRepair(),
            PersonalisationRepair(),
            SizeRepair(),
            LinkRepair(),
            BrandRepair(design_system),  # Last before QA gate
        ]
        if insert_only:
            # Size strips comments. Dark mode declares dark support that the email may not have,
            # which makes dark text unreadable on a dark page.
            stages = [s for s in stages if not isinstance(s, SizeRepair | DarkModeRepair)]
        return stages
