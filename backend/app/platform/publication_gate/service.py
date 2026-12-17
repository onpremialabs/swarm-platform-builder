"""Persistencia y lectura del informe de la compuerta (SPEC-032 AC6).

El informe vigente de un artículo es el **último cuya huella coincide con su
cuerpo**: si el texto cambió desde la evaluación, ese informe ya no describe lo
que se publicaría y hay que reevaluar. Cada evaluación inserta una fila nueva; no
se sobrescribe.
"""
import hashlib
import logging
from typing import Any, Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.article import ArticleModel
from app.models.publication_gate_report import PublicationGateReportModel
from app.platform.publication_gate.config import GateConfig
from app.platform.publication_gate.gate import GateReport, evaluate_gate
from app.platform.publication_gate.reference_resolver import CRITERION as EXISTENCE
from app.platform.publication_gate.structure import CRITERION as STRUCTURE
from app.platform.publication_gate.types import CriterionResult, CriterionStatus
from app.platform.paper_type_rules import full_type


logger = logging.getLogger(__name__)


def text_sha256(text: Optional[str]) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


async def latest_report(session: AsyncSession, article_id: UUID) -> Optional[PublicationGateReportModel]:
    result = await session.execute(
        select(PublicationGateReportModel)
        .where(PublicationGateReportModel.article_id == article_id)
        .order_by(PublicationGateReportModel.created_at.desc())
        .limit(1)
    )
    return result.scalars().first()


async def _paper_type(session: AsyncSession, article: ArticleModel) -> tuple:
    """`(tipo, desconocido)`: el tipo de paper del artículo según su plantilla."""
    stored = getattr(article, "paper_type", None)
    if not stored:
        return None, False
    from app.modules.agents.domain import pipeline_templates  # perezoso: evita un ciclo de imports
    from app.platform.projects.resolution import slug_for_article

    package = pipeline_templates.package(await slug_for_article(session, article))
    if package.paper_types is None:
        return None, True
    try:
        return full_type(package, stored), False
    except KeyError:
        return None, True


def is_current(report: Optional[PublicationGateReportModel], article: ArticleModel) -> bool:
    """¿El informe describe el texto actual del artículo, su tipo de paper (SPEC-046/AC13) y,
    si evaluó cifras sin origen, el material del autor con el que se comprobaron (AC17)?"""
    if report is None:
        return False
    criteria = report.criteria or {}
    if report.text_sha256 != text_sha256(article.body):
        return False
    if criteria.get("paper_type") != getattr(article, "paper_type", None):
        return False
    from app.platform.publication_gate.unsourced_figures import origins_sha256

    recorded = criteria.get("figure_origins_sha256")
    return recorded is None or recorded == origins_sha256(article)


async def _run_judge(citations, config: GateConfig, agent_settings, judge_call, progress=None) -> None:
    """Juzga las citas pendientes (T23.4). Un juez no independiente o caído no aborta la
    evaluación: las citas quedan `not_verified` (`judge_unavailable`) y el informe lo dice."""
    from app.platform.publication_gate.citation_judge import JudgeConfigError, judge_links

    try:
        await judge_links(
            citations, config.citation_support_min_overlap,
            agent_settings=agent_settings, call=judge_call, progress=progress,
        )
    except JudgeConfigError as exc:
        logger.error("Juez de citas no disponible: %s", exc)
    except Exception as exc:  # falla cerrada, sin tumbar la compuerta
        logger.error("El juez de citas abortó (%s): %s", type(exc).__name__, exc)


async def evaluate_and_store(
    session: AsyncSession,
    article: ArticleModel,
    config: GateConfig,
    sources: Optional[list] = None,
    *,
    run_id: Optional[UUID] = None,
    created_by: Optional[UUID] = None,
    review: Optional[dict] = None,
    citation_map_unavailable: bool = False,
    agent_settings: Optional[dict] = None,
    judge_call: Any = None,
    judge_progress: Any = None,
    uncovered_sections: Optional[list] = None,
    **resolver_kwargs: Any,
) -> tuple[PublicationGateReportModel, GateReport]:
    """Evalúa el texto actual del artículo y guarda el informe (sin hacer commit).

    La estructura que se exige es la del tipo de paper del artículo (SPEC-046/AC6).
    `uncovered_sections` son las que la investigación dejó sin evidencia; sin ellas (una
    reevaluación) se conservan las del informe anterior del mismo tipo (AC10).
    """
    citations = None
    if config.citation_support_min_overlap is not None:
        from app.platform.citations import current_citation_map
        # Si el guardado del mapa falló, `None` -> `map_unavailable` (not_verified), no se omite.
        citations = None if citation_map_unavailable else await current_citation_map(session, article)
        if config.citation_judge and citations:
            # El juez compara su modelo con el del redactor **de este proyecto**.
            from app.platform.projects import generated  # perezoso: evita un ciclo de imports
            from app.platform.projects.resolution import slug_for_article

            with generated.scope(await slug_for_article(session, article)):
                await _run_judge(citations, config, agent_settings, judge_call, judge_progress)
    paper_type, unknown_type = await _paper_type(session, article)
    figure_origins = None
    if paper_type is not None and paper_type.unsourced_figures:
        from app.platform.publication_gate.unsourced_figures import origin_texts

        if citations is None and not citation_map_unavailable:
            # El fragmento de la cita que acompaña a una cifra es un origen (AC17).
            from app.platform.citations import current_citation_map
            citations = await current_citation_map(session, article)
        figure_origins = origin_texts(article)
    report = await evaluate_gate(
        article.body or "", sources or [], config,
        created_at=getattr(article, "created_at", None), citations=citations,
        paper_type=paper_type, figure_origins=figure_origins, **resolver_kwargs,
    )
    if unknown_type:
        # La plantilla ya no declara el tipo guardado: no se comprueba contra otro.
        report.criteria = [
            c if c.criterion != STRUCTURE else CriterionResult(
                STRUCTURE, CriterionStatus.NOT_VERIFIED,
                [{"section": article.paper_type, "problem": "unknown_paper_type"}])
            for c in report.criteria
        ]
    if not sources:
        # Sin fuentes estructuradas no hay nada que resolver, y un manuscrito sin
        # referencias comprobables no se aprueba por ausencia (ADR-0011).
        report.criteria[0] = CriterionResult(
            EXISTENCE, CriterionStatus.NOT_VERIFIED,
            [{"index": 0, "title": "", "status": "not_verified",
              "reason": "no hay referencias estructuradas que comprobar"}],
        )
    criteria = report.as_dict()
    if review is not None:
        # La revisión que acompañó a este texto: `can_publish` la lee de aquí, porque
        # fuera del pipeline ya no queda rastro de ella (SPEC-032/AC10).
        criteria["review"] = review
    if figure_origins is not None:
        # Si la propuesta, la descripción o los componentes cambian, hay que reevaluar.
        from app.platform.publication_gate.unsourced_figures import origins_sha256

        criteria["figure_origins_sha256"] = origins_sha256(article)
    if getattr(article, "paper_type", None):
        criteria["paper_type"] = article.paper_type
        if uncovered_sections is None:
            previous = await latest_report(session, article.id)
            previous_criteria = (previous.criteria or {}) if previous else {}
            if previous_criteria.get("paper_type") == article.paper_type:
                uncovered_sections = previous_criteria.get("uncovered_sections")
        criteria["uncovered_sections"] = list(uncovered_sections or [])
        for c in criteria["criteria"]:
            if c["criterion"] == STRUCTURE and criteria["uncovered_sections"]:
                c["summary"]["uncovered"] = [u["label"] for u in criteria["uncovered_sections"]]
    row = PublicationGateReportModel(
        article_id=article.id,
        run_id=run_id,
        text_sha256=text_sha256(article.body),
        criteria=criteria,
        sources=report.sources,
        created_by=created_by,
    )
    session.add(row)
    await session.flush()
    return row, report
