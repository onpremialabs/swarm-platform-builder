"""Comprobación determinista del RAG contra los mínimos de la plantilla (SPEC-043 / T31.3, AC5).

Antes de lanzar un plan que incluye al Investigador se cuenta, **sin LLM ni embeddings**, cuántas
fuentes citables y fragmentos sustantivos hay en la biblioteca del proyecto, y si no llegan a
`research.min_sources` / `research.min_substantive_fragments` se dice qué falta y qué lo
resuelve. La cuenta es la de `literature/evidence.py`, la misma de la abstención del
Investigador: el aviso previo y la abstención no pueden contradecirse.

  - **Sin recibir el nombre de colección**: se deriva de `project_id` con `ProjectContext`.
  - **Sin nombrar agentes**: quién investiga lo dice el llamador (`research_agents`).
  - Si el índice no se puede leer, el resultado es `unavailable` y **no** «faltan fuentes».
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Collection, Dict, List, Optional, Sequence
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.platform import library
from app.platform.capabilities import rag
from app.platform.capabilities.literature import evidence
from app.platform.project_context import ProjectContext

logger = logging.getLogger(__name__)

#: Acciones que resuelven cada carencia (las mismas vías que ofrece la abstención del Investigador).
ACCION_FUENTES = (
    "Sube un PDF, importa por DOI o acepta candidatos en la biblioteca y, a cada documento sin "
    "identificador, verifica su DOI, complétale los autores o decláralo «aportado por el autor»."
)
ACCION_CONTENIDO = (
    "Sube el PDF completo de las fuentes (si solo tienen el resumen, o solo se indexó la "
    "bibliografía) o reindexa los documentos ya guardados."
)


@dataclass(frozen=True)
class RagReadiness:
    #: `False` si el plan no incluye al Investigador: no hay nada que comprobar.
    applicable: bool
    #: `True` si no se pudo leer el índice; no se afirma que falten fuentes.
    unavailable: bool = False
    assessment: Optional[evidence.EvidenceAssessment] = None
    messages: List[str] = field(default_factory=list)
    actions: List[str] = field(default_factory=list)

    @property
    def ready(self) -> bool:
        """Se puede lanzar: no aplica, o aplica y se alcanzan los dos mínimos."""
        if not self.applicable:
            return True
        return not self.unavailable and self.assessment is not None and self.assessment.ok

    def as_dict(self) -> Dict[str, Any]:
        a = self.assessment
        return {
            "applicable": self.applicable,
            "ready": self.ready,
            "unavailable": self.unavailable,
            "verified_sources": a.verified_sources if a else None,
            "min_sources": a.min_sources if a else None,
            "substantive_fragments": a.substantive_fragments if a else None,
            "min_substantive_fragments": a.min_substantive_fragments if a else None,
            "missing_sources": a.missing_sources if a else None,
            "missing_fragments": a.missing_fragments if a else None,
            "reason": a.reason if a else None,
            "messages": list(self.messages),
            "actions": list(self.actions),
        }


def _mensajes(a: evidence.EvidenceAssessment) -> tuple[List[str], List[str]]:
    msgs: List[str] = []
    acciones: List[str] = []
    if not a.sources_ok:
        msgs.append(f"{a.verified_sources} de {a.min_sources} fuentes verificadas.")
        acciones.append(ACCION_FUENTES)
    if not a.fragments_ok:
        msgs.append(f"{a.substantive_fragments} de {a.min_substantive_fragments} fragmentos sustantivos.")
        acciones.append(ACCION_CONTENIDO)
    return msgs, acciones


async def check_rag_readiness(
    session: AsyncSession,
    project_id: UUID,
    plan: Sequence[str],
    *,
    research_agents: Collection[str],
    min_sources: int,
    min_substantive_fragments: int,
    bucket: Optional[str] = None,
) -> RagReadiness:
    """¿Alcanza la biblioteca del proyecto los mínimos de la plantilla para este plan?

    `min_sources` y `min_substantive_fragments` salen de `research` en `template.yaml`
    (no de la petición). `bucket` es el `rag_collection` del perfil del Investigador; sin él,
    el predeterminado, como el propio Investigador.
    """
    if not any(a in research_agents for a in plan):
        return RagReadiness(applicable=False)

    coleccion = ProjectContext(project_id=project_id).collection(bucket or settings.QDRANT_COLLECTION)

    citables = await library.citable_documents(session, project_id)
    por_doc: Dict[str, List[Dict[str, Any]]] = {}
    solo_resumen = set()
    try:
        for fila in citables:
            if not fila.doc_id:
                continue  # citable sin texto indexado: cuenta como fuente, no aporta fragmentos
            por_doc[fila.doc_id] = await rag.list_doc_chunks(
                settings.QDRANT_URL, coleccion, fila.doc_id, settings.QDRANT_API_KEY)
            if fila.text_status == library.TextStatus.ABSTRACT_ONLY.value:
                solo_resumen.add(fila.doc_id)
    except Exception as exc:
        logger.warning("RAG previo al lanzamiento: no se pudo leer el índice: %s", exc)
        return RagReadiness(
            applicable=True, unavailable=True,
            messages=["No se pudo leer el índice de documentos; no se puede comprobar la evidencia."],
            actions=["Reintenta en unos instantes o revisa que el servicio de búsqueda esté disponible."],
        )

    a = evidence.assess(
        verified_sources=len(citables),
        substantive_fragments=evidence.contar_sustantivos(por_doc, solo_resumen),
        min_sources=min_sources, min_substantive_fragments=min_substantive_fragments,
    )
    msgs, acciones = _mensajes(a)
    return RagReadiness(applicable=True, assessment=a, messages=msgs, actions=acciones)
