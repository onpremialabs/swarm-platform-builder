"""La compuerta: ejecuta los criterios en orden y compone el informe (SPEC-032 AC5).

Se evalúa sobre el **texto final** (el que se publicaría) y no nombra agentes ni
disciplinas: lo que se aplica y con qué parámetros lo declara el proyecto.
Orden (FW §20, los criterios sin LLM primero): 1) resolver y enriquecer las
referencias, 2) validar su estructura, 3) marcadores, 4) estructura IMRaD,
5) cifras sin origen (solo los tipos de paper que lo declaran), 6) retractaciones (si el proyecto
las declara), 7) criterios `not_implemented`.
"""
from dataclasses import dataclass, field, replace
from datetime import datetime
import logging
from typing import Any, Optional, Sequence

from app.platform.metrics import observe_gate_criterion
from app.platform.projects.paper_types import PaperType

from app.platform.publication_gate.citation_judge import citation_report
from app.platform.publication_gate.citation_support import check_citation_support
from app.platform.publication_gate.config import GateConfig
from app.platform.publication_gate.explain import explain
from app.platform.publication_gate.placeholders import check_placeholders
from app.platform.publication_gate.reference_resolver import check_reference_existence
from app.platform.publication_gate.references import check_reference_structure
from app.platform.publication_gate.retractions import check_retractions
from app.platform.publication_gate.structure import CRITERION as STRUCTURE
from app.platform.publication_gate.structure import check_structure, check_type_structure
from app.platform.publication_gate.types import CriterionResult
from app.platform.publication_gate.unsourced_figures import check_unsourced_figures


logger = logging.getLogger(__name__)


@dataclass
class GateReport:
    criteria: list
    #: Fuentes tras resolver y enriquecer; las que usa el resto de la compuerta.
    sources: list = field(default_factory=list)
    #: Criterios declarados sin dato todavía: `{"id", "phase"}`. No bloquean.
    pending: list = field(default_factory=list)
    #: criterio → agente responsable (`gate.responsible`).
    responsible: dict = field(default_factory=dict)
    #: criterio → `{"summary", "actions"}` (ver `explain.py`).
    explanations: dict = field(default_factory=dict)

    @property
    def blockers(self) -> list:
        return [c for c in self.criteria if c.blocking]

    @property
    def passed(self) -> bool:
        return not self.blockers

    def as_dict(self) -> dict:
        return {
            "passed": self.passed,
            "criteria": [
                {
                    "criterion": c.criterion,
                    "status": c.status.value,
                    "evidence": c.evidence,
                    "advisory": c.advisory,
                    # A quién se devuelve si bloquea (AC14); la Fase 2 lo automatizará.
                    "responsible_agent": self.responsible.get(c.criterion),
                    **self.explanations.get(c.criterion, {"summary": {"code": c.criterion}, "actions": []}),
                }
                for c in self.criteria
            ],
            "pending": self.pending,
        }


async def evaluate_gate(
    text: str,
    sources: list,
    config: GateConfig,
    *,
    created_at: datetime | None = None,
    now: datetime | None = None,
    citations: list | None = None,
    citation_support_enforce: bool | None = None,
    paper_type: PaperType | None = None,
    figure_origins: Optional[Sequence[str]] = None,
    **resolver_kwargs: Any,
) -> GateReport:
    """`created_at` es el dato de creación del artículo (lo pasa el servicio; la
    compuerta no conoce agentes ni modelos) y sirve a la comprobación de fechas."""
    existence, enriched = await check_reference_existence(
        sources, config.references, **resolver_kwargs
    )
    criteria: list[CriterionResult] = [
        existence,
        check_reference_structure(enriched),
        check_placeholders(
            text, config.placeholders, dates=config.dates, created_at=created_at, now=now
        ),
        check_structure(text, config.sections, config.titles) if paper_type is None
        else check_type_structure(text, paper_type),
    ]
    if paper_type is not None and paper_type.unsourced_figures:
        # AC17: sin LLM. Los orígenes los reúne el servicio; sin ellos no se aprueba por ausencia.
        criteria.append(check_unsourced_figures(text, figure_origins, citations))
    if config.citation_support_min_overlap is not None:
        # `citations=None` (no se pudo leer el mapa) -> not_verified, no se omite.
        soporte = check_citation_support(
            text, citations, config.citation_support_min_overlap, judge_required=config.citation_judge,
        )
        if citation_support_enforce is None:
            from app.core.config import settings
            citation_support_enforce = settings.CITATION_SUPPORT_ENFORCE
        if not citation_support_enforce:
            # Modo aviso: el informe dice `not_verified` y por qué, pero no bloquea.
            soporte = replace(soporte, advisory=True)
        criteria.append(soporte)
    if config.retractions is not None:
        # Sobre las fuentes ya resueltas (con DOI); sale por la misma puerta de egress.
        criteria.append(await check_retractions(
            enriched, config.retractions, config.references,
            **{k: v for k, v in resolver_kwargs.items() if k in ("fetch", "sleep", "clock")},
        ))
    pending = [{"id": p.id, "phase": p.phase} for p in config.pending]
    for c in criteria:
        observe_gate_criterion(c.criterion, c.status.value)
        logger.info(
            "Compuerta: %s → %s", c.criterion, c.status.value,
            extra={"event": "gate_criterion", "criterion": c.criterion, "status": c.status.value},
        )
    sections = config.sections if paper_type is None else [
        s.id for s in paper_type.sections if not s.optional
    ]
    explicaciones = explain(criteria, enriched, sections, config.responsible)
    if paper_type is not None:
        # El informe nombra el tipo (SPEC-046/AC6).
        explicaciones[STRUCTURE]["summary"]["paper_type"] = {
            "id": paper_type.id, "name": paper_type.name,
        }
    if config.citation_support_min_overlap is not None and "citation_support" in explicaciones:
        # AC7 (T23.4): recuento por estado y muestra para verificación humana.
        explicaciones["citation_support"]["summary"].update(
            citation_report(citations, config.citation_sample_size),
            judge=config.citation_judge,
        )
    return GateReport(
        criteria=criteria, sources=enriched, pending=pending, responsible=dict(config.responsible),
        explanations=explicaciones,
    )
