"""Persistencia, edición, aprobación y traza del plan (SPEC-043 / T31.4, AC10, AC15).

El planificador (`propose.py`) propone sin guardar nada; aquí el plan se vuelve un registro
del artículo (`agent_plans`) con la traza que pide AC10:

  - el contexto que recibió el planificador **sin datos personales** (`context_digest`);
  - el modelo, el plan propuesto y el resultado de **cada** regla de validación;
  - las preguntas hechas;
  - cada edición de la persona (diff, quién y cuándo): editar no pisa la fila, la anterior
    pasa a `superseded` y nace otra `proposed` que arrastra el historial de ediciones;
  - quién aprobó y cuándo (AC15: solo la persona autora o administradora; la comprobación de
    permiso es del llamador, esto aplica las reglas de estado).

Este módulo no importa ni nombra a ningún agente concreto: todo sale del catálogo.
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Dict, List, Mapping, Optional, Sequence
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.agent_plan import AgentPlanModel
from app.platform.planner.catalog import Catalog
from app.platform.planner.propose import PlanProposal
from app.platform.planner.validate import (
    EMPTY_PLAN, MISSING_WRITER, MUST_END_WITH_CLOSING_AGENT, UNKNOWN_AGENT, PlanValidation,
    validate_plan,
)
from app.platform.flow_validation import CYCLE

PROPOSED, APPROVED, SUPERSEDED = "proposed", "approved", "superseded"

#: Las reglas de `validate_plan` que se reportan una a una, con su resultado (AC10). Las de
#: `flow_rules` de la plantilla (`missing_dependency`, `wrong_order`) se suman si aparecen.
BASE_RULES = (EMPTY_PLAN, UNKNOWN_AGENT, CYCLE, MISSING_WRITER, MUST_END_WITH_CLOSING_AGENT,
              "missing_dependency", "wrong_order")

MAX_MODEL_LEN = 128


class PlanError(Exception):
    """Operación no válida sobre el plan (estado o entrada). `status` es el HTTP sugerido."""

    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


# ── Contexto sin datos personales ───────────────────────────────────────────

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_PHONE = re.compile(r"(?<!\w)\+?\d[\d\s().-]{7,}\d(?!\w)")


def scrub(texto: Any, limite: int = 300) -> str:
    """Texto sin correos ni teléfonos y recortado: lo único que sale del diálogo hacia la traza."""
    t = _EMAIL.sub("[correo]", str(texto or ""))
    t = _PHONE.sub("[teléfono]", t)
    return re.sub(r"\s+", " ", t).strip()[:limite]


def texto_cita(valor: Any) -> Any:
    return valor.get("value") if isinstance(valor, Mapping) else valor


def context_digest(context: Optional[Mapping[str, Any]],
                   answers: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    """Resumen estructurado del contexto: enfoque, palabras clave, formato y **solo las preguntas**.

    Las respuestas literales (y las citas del diálogo) no se guardan: pueden llevar datos de
    la persona. Lo que queda es lo que condiciona el plan, con correos y teléfonos enmascarados.
    """
    ctx = context or {}
    claves = ctx.get("keywords") or []
    if isinstance(claves, str):
        claves = [claves]
    preguntas = list(dict.fromkeys(
        [str(q) for q in (answers or {})] + [str(q) for q in (ctx.get("answers") or {})]))
    return {
        "focus": scrub(texto_cita(ctx.get("focus"))) or None,
        "keywords": [scrub(texto_cita(k), 80) for k in claves if texto_cita(k)],
        "scientific_format": scrub(texto_cita(ctx.get("scientific_format")), 40) or None,
        "questions_answered": [scrub(q, 200) for q in preguntas],
    }


def context_hint(context: Optional[Mapping[str, Any]],
                 answers: Optional[Mapping[str, Any]] = None) -> Optional[str]:
    """Texto que se pasa al planificador: el contexto estructurado y las respuestas."""
    ctx = context or {}
    lineas: List[str] = []
    for campo, etiqueta in (("focus", "Enfoque"), ("scientific_format", "Formato científico")):
        v = texto_cita(ctx.get(campo))
        if v:
            lineas.append(f"{etiqueta}: {v}")
    claves = ctx.get("keywords") or []
    if claves:
        lineas.append("Palabras clave: " + ", ".join(str(texto_cita(k)) for k in claves))
    todas: Dict[str, Any] = {**(ctx.get("answers") or {}), **(answers or {})}
    for q, a in todas.items():
        lineas.append(f"{q}: {texto_cita(a)}")
    return "\n".join(lineas) or None


# ── Validación: resultado de cada regla ─────────────────────────────────────

def rule_results(validation: PlanValidation) -> List[Dict[str, Any]]:
    """Una entrada por regla: `passed` y, si falla, los motivos (AC10)."""
    codigos = list(BASE_RULES) + [i.code for i in validation.issues if i.code not in BASE_RULES]
    return [
        {"rule": c,
         "passed": not any(i.code == c and i.severity == "error" for i in validation.issues),
         "messages": [i.message for i in validation.issues if i.code == c]}
        for c in dict.fromkeys(codigos)
    ]


def build_validation(validation: PlanValidation, readiness: Any = None) -> Dict[str, Any]:
    rag = readiness.as_dict() if readiness is not None else None
    rag_ok = True if readiness is None else bool(readiness.ready)
    return {
        "plan": validation.as_dict(),
        "rules": rule_results(validation),
        "rag": rag,
        "ready_to_launch": validation.valid and rag_ok,
    }


# ── Diff de ediciones ───────────────────────────────────────────────────────

def _agentes(plan: Mapping[str, Any]) -> List[Dict[str, Any]]:
    return list(plan.get("agents") or [])


def diff_plans(before: Mapping[str, Any], after: Mapping[str, Any]) -> Dict[str, Any]:
    """Qué cambió entre dos planes: agentes quitados/añadidos, orden y modelos."""
    a, b = _agentes(before), _agentes(after)
    na, nb = [x["agent"] for x in a], [x["agent"] for x in b]
    comunes_a = [n for n in na if n in nb]
    comunes_b = [n for n in nb if n in na]
    ma = {x["agent"]: x.get("model") for x in a}
    mb = {x["agent"]: x.get("model") for x in b}
    return {
        "added": [n for n in nb if n not in na],
        "removed": [n for n in na if n not in nb],
        "reordered": comunes_a != comunes_b,
        "sequence_before": na,
        "sequence_after": nb,
        "model_changes": [{"agent": n, "from": ma[n], "to": mb[n]}
                          for n in comunes_a if ma[n] != mb[n]],
    }


def _vacio(d: Mapping[str, Any]) -> bool:
    return not (d["added"] or d["removed"] or d["reordered"] or d["model_changes"])


# ── Alta, edición y aprobación ──────────────────────────────────────────────

def plan_json(proposal: PlanProposal, models: Optional[Mapping[str, str]] = None) -> Dict[str, Any]:
    models = models or {}
    return {
        "agents": [{"agent": s.agent, "reason": s.reason,
                    **({"model": models[s.agent]} if models.get(s.agent) else {})}
                   for s in proposal.steps],
        "rationale": proposal.rationale,
    }


async def latest_plan(session: AsyncSession, article_id: UUID) -> Optional[AgentPlanModel]:
    res = await session.execute(
        select(AgentPlanModel).where(AgentPlanModel.article_id == article_id)
        .order_by(AgentPlanModel.created_at.desc(), AgentPlanModel.id).limit(1))
    return res.scalars().first()


async def get_plan(session: AsyncSession, article_id: UUID, plan_id: UUID) -> Optional[AgentPlanModel]:
    res = await session.execute(
        select(AgentPlanModel).where(AgentPlanModel.id == plan_id,
                                     AgentPlanModel.article_id == article_id))
    return res.scalars().first()


async def list_plans(session: AsyncSession, article_id: UUID) -> List[AgentPlanModel]:
    res = await session.execute(
        select(AgentPlanModel).where(AgentPlanModel.article_id == article_id)
        .order_by(AgentPlanModel.created_at, AgentPlanModel.id))
    return list(res.scalars().all())


async def _supersede_open(session: AsyncSession, article_id: UUID, new_id: UUID, now: datetime) -> None:
    """Un artículo tiene un solo plan vigente: lo anterior queda `superseded`."""
    for p in await list_plans(session, article_id):
        if p.status != SUPERSEDED and p.id != new_id:
            p.status = SUPERSEDED
            p.superseded_by = new_id
            p.superseded_at = now


async def create_plan(
    session: AsyncSession, *, article_id: UUID, project_id: UUID, user_id: Optional[UUID],
    proposal: PlanProposal, context: Optional[Mapping[str, Any]], answers: Optional[Mapping[str, Any]],
    readiness: Any, now: Optional[datetime] = None,
) -> AgentPlanModel:
    now = now or datetime.utcnow()
    digest = context_digest(context, answers)
    fila = AgentPlanModel(
        article_id=article_id, project_id=project_id, plan=plan_json(proposal),
        context_digest=digest, model=proposal.model,
        validation=build_validation(proposal.validation, readiness),
        questions=list(digest["questions_answered"]), edits=[], status=PROPOSED,
        created_by=user_id, created_at=now,
    )
    session.add(fila)
    await session.flush()
    await _supersede_open(session, article_id, fila.id, now)
    await session.commit()
    await session.refresh(fila)
    return fila


def normalize_agents(items: Sequence[Mapping[str, Any]], old: Mapping[str, Any]) -> List[Dict[str, Any]]:
    """Agentes de una edición: conserva el motivo previo si no se da; modelo opcional."""
    previos = {x["agent"]: x for x in _agentes(old)}
    out: List[Dict[str, Any]] = []
    for i, it in enumerate(items):
        nombre = it.get("agent") if isinstance(it, Mapping) else None
        if not isinstance(nombre, str) or not nombre.strip():
            raise PlanError(f"agents[{i}] necesita 'agent'")
        nombre = nombre.strip()
        modelo = it.get("model")
        if modelo is not None and (not isinstance(modelo, str) or len(modelo) > MAX_MODEL_LEN):
            raise PlanError(f"agents[{i}].model no es válido")
        motivo = it.get("reason") or previos.get(nombre, {}).get("reason") or "añadido por la persona"
        entrada: Dict[str, Any] = {"agent": nombre, "reason": str(motivo)[:500]}
        modelo = modelo if "model" in it else previos.get(nombre, {}).get("model")
        if modelo:
            entrada["model"] = modelo
        out.append(entrada)
    return out


async def edit_plan(
    session: AsyncSession, *, plan: AgentPlanModel, user_id: Optional[UUID],
    agents: Sequence[Mapping[str, Any]], catalog: Catalog, existing_output: bool,
    readiness: Any, now: Optional[datetime] = None,
) -> AgentPlanModel:
    """Nueva versión del plan con la edición; la anterior pasa a `superseded` con diff, quién y cuándo."""
    if plan.status != PROPOSED:
        raise PlanError(
            "Solo se edita el plan vigente en estado 'proposed'"
            + (": este ya está aprobado; pide un plan nuevo" if plan.status == APPROVED else
               ": este plan fue reemplazado por otra versión"), 409)
    now = now or datetime.utcnow()
    nuevos = normalize_agents(agents, plan.plan)
    nuevo_plan = {**plan.plan, "agents": nuevos}
    diff = diff_plans(plan.plan, nuevo_plan)
    if _vacio(diff):
        raise PlanError("La edición no cambia el plan", 422)
    validacion = validate_plan([a["agent"] for a in nuevos], catalog, existing_output)
    fila = AgentPlanModel(
        article_id=plan.article_id, project_id=plan.project_id, plan=nuevo_plan,
        context_digest=plan.context_digest, model=plan.model,
        validation=build_validation(validacion, readiness), questions=list(plan.questions or []),
        edits=list(plan.edits or []) + [{
            "at": now.isoformat(), "by": str(user_id) if user_id else None,
            "from_plan_id": str(plan.id), "diff": diff,
        }],
        status=PROPOSED, created_by=plan.created_by, created_at=now,
    )
    session.add(fila)
    await session.flush()
    await _supersede_open(session, plan.article_id, fila.id, now)
    await session.commit()
    await session.refresh(fila)
    return fila


async def approve_plan(
    session: AsyncSession, *, plan: AgentPlanModel, user_id: UUID, now: Optional[datetime] = None,
) -> AgentPlanModel:
    """Aprueba un plan `proposed` y válido. Quién y cuándo quedan en la fila (AC10, AC15).

    Aprobar el plan no aprueba la publicación (SPEC-032): esto solo autoriza lanzarlo.
    """
    if plan.status != PROPOSED:
        raise PlanError(f"El plan está '{plan.status}': solo se aprueba uno 'proposed'", 409)
    if not (plan.validation or {}).get("ready_to_launch"):
        raise PlanError(
            "El plan no está listo para lanzar: no cumple las reglas de validación "
            "o falta evidencia en la biblioteca del proyecto", 409)
    plan.status = APPROVED
    plan.approved_by = user_id
    plan.approved_at = now or datetime.utcnow()
    await session.commit()
    await session.refresh(plan)
    return plan


# ── Lectura y traza de explicabilidad ───────────────────────────────────────

def plan_as_dict(p: AgentPlanModel) -> Dict[str, Any]:
    iso = lambda d: d.isoformat() if d else None  # noqa: E731
    return {
        "id": str(p.id), "article_id": str(p.article_id), "project_id": str(p.project_id),
        "status": p.status, "plan": p.plan, "model": p.model,
        "context_digest": p.context_digest, "validation": p.validation,
        "questions": p.questions or [], "edits": p.edits or [],
        "created_by": str(p.created_by) if p.created_by else None, "created_at": iso(p.created_at),
        "approved_by": str(p.approved_by) if p.approved_by else None, "approved_at": iso(p.approved_at),
        "superseded_by": str(p.superseded_by) if p.superseded_by else None,
        "superseded_at": iso(p.superseded_at),
        "launches": p.launches or [],
        "ready_to_launch": bool((p.validation or {}).get("ready_to_launch")) and p.status == PROPOSED,
    }


#: Nombre con el que el plan aparece en la traza (el mismo que su cascada de modelo).
TRACE_AGENT = "planner"


def trace_steps(plans: Sequence[AgentPlanModel]) -> List[Dict[str, Any]]:
    """El plan como pasos de explicabilidad, con la forma de los de `/explain` (T9.1).

    Una entrada por hecho: la propuesta (modelo, contexto sin datos personales, plan y cada
    regla), cada edición (diff, quién y cuándo) y cada aprobación. En orden cronológico.
    """
    pasos: List[Dict[str, Any]] = []
    for p in plans:
        previas = list(p.edits or [])
        if not previas:
            pasos.append({
                "agent_name": TRACE_AGENT, "step": "proposal", "plan_id": str(p.id),
                "at": p.created_at.isoformat(), "by": str(p.created_by) if p.created_by else None,
                "model": p.model, "input_digest": p.context_digest, "questions": p.questions or [],
                "output": p.plan,
                "decision": {"valid": p.validation.get("plan", {}).get("valid"),
                             "rules": p.validation.get("rules", []), "rag": p.validation.get("rag"),
                             "ready_to_launch": p.validation.get("ready_to_launch")},
            })
        else:
            e = previas[-1]
            pasos.append({
                "agent_name": TRACE_AGENT, "step": "edit", "plan_id": str(p.id),
                "from_plan_id": e.get("from_plan_id"), "at": e["at"], "by": e.get("by"),
                "diff": e["diff"], "output": p.plan,
                "decision": {"valid": p.validation.get("plan", {}).get("valid"),
                             "rules": p.validation.get("rules", []),
                             "ready_to_launch": p.validation.get("ready_to_launch")},
            })
        if p.approved_at:
            pasos.append({
                "agent_name": TRACE_AGENT, "step": "approval", "plan_id": str(p.id),
                "at": p.approved_at.isoformat(), "by": str(p.approved_by) if p.approved_by else None,
            })
        for e in (p.launches or []):
            pasos.append({
                "agent_name": TRACE_AGENT, "step": "launch", "plan_id": str(p.id),
                "at": e["at"], "by": e.get("by"), "outcome": e.get("outcome"),
                "resume": e.get("resume"), "output": {"sequence": e.get("sequence"),
                                                      "models": e.get("models")},
                "ignored_client_sequence": e.get("ignored_client_sequence"),
                "decision": {"reasons": e.get("reasons", [])},
            })
    return sorted(pasos, key=lambda s: s["at"])
