"""Ejecutar por `plan_id` (SPEC-043 / T31.5, AC7, AC8, AC15).

Un plan aprobado es lo que se ejecuta: la secuencia sale de él y no de lo que mande el
cliente. Aprobar el plan **no** aprueba la publicación (SPEC-032): solo autoriza lanzarlo.

Dos cosas no se dan por buenas al lanzar, porque la aprobación pudo ser de hace tiempo:
el plan se **revalida** contra el catálogo actual y el RAG se **vuelve a comprobar**. Si algo
ya no se cumple, el lanzamiento se niega con el motivo **por regla** y queda registrado.

El modelo que el plan fija por agente entra como ajuste de la ejecución, el primer escalón
de `resolve_agent_model`: no se salta la cascada (la protección de espacio de nombres del
proveedor sigue aplicando).

Este módulo no importa ni nombra a ningún agente concreto: todo sale del plan y del catálogo.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional, Sequence

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.agent_plan import AgentPlanModel
from app.platform.planner.plans import APPROVED, PlanError
from app.platform.planner.validate import PlanValidation

#: Regla con la que se reporta que el RAG ya no alcanza los mínimos.
RAG_RULE = "rag_readiness"


def plan_sequence(plan: AgentPlanModel) -> List[str]:
    return [str(a["agent"]) for a in (plan.plan or {}).get("agents", [])]


def plan_models(plan: AgentPlanModel) -> Dict[str, str]:
    """`{agente: modelo}` de los agentes del plan que fijan uno."""
    return {str(a["agent"]): str(a["model"])
            for a in (plan.plan or {}).get("agents", []) if a.get("model")}


def require_approved(plan: Optional[AgentPlanModel]) -> AgentPlanModel:
    """El plan existe y está `approved`; si no, `PlanError` (404 o 409)."""
    if plan is None:
        raise PlanError("Plan not found", 404)
    if plan.status != APPROVED:
        raise PlanError(
            f"El plan está '{plan.status}': solo se ejecuta un plan aprobado por una persona", 409)
    return plan


def denial_reasons(validation: PlanValidation, readiness: Any) -> List[Dict[str, Any]]:
    """Motivos por regla por los que el plan ya no se puede lanzar (vacío: se puede)."""
    motivos: List[Dict[str, Any]] = [
        {"rule": i.code, "message": i.message, "agents": list(i.agents)} for i in validation.blocking]
    if readiness is not None and not readiness.ready:
        msgs = list(readiness.messages) or ["No se pudo comprobar que el RAG tenga evidencia suficiente"]
        motivos.append({"rule": RAG_RULE, "message": " ".join(msgs),
                        "actions": list(readiness.actions)})
    return motivos


def apply_plan_models(agent_settings: Dict[str, Dict[str, Any]], models: Dict[str, str]) -> None:
    """Los modelos del plan, como ajustes de la ejecución (escalón 1 de la cascada).

    Mandan sobre lo que traiga el cliente en `agent_settings` y sobre el perfil (que solo
    rellena lo que falta); el resto de la cascada sigue siendo `resolve_agent_model`.
    """
    for agente, modelo in models.items():
        agent_settings.setdefault(agente, {})["model"] = modelo


def ignored_sequence_note(plan_id: Any, client: Sequence[str], plan: Sequence[str]) -> Optional[str]:
    """Aviso si el cliente mandó una `flow_sequence` distinta de la del plan (AC7)."""
    if client and list(client) != list(plan):
        return (f"plan {plan_id}: se ignora la flow_sequence del cliente {list(client)}; "
                f"se ejecuta la del plan {list(plan)}")
    return None


async def record_launch(
    session: AsyncSession, plan: AgentPlanModel, *, by: Any, outcome: str, resume: bool,
    sequence: Sequence[str], models: Dict[str, str], ignored: Optional[Sequence[str]] = None,
    reasons: Optional[List[Dict[str, Any]]] = None, now: Optional[datetime] = None,
) -> None:
    """Deja el intento de lanzamiento en la traza del plan (`agent_plans.launches`)."""
    entrada = {
        "at": (now or datetime.utcnow()).isoformat(), "by": str(by) if by else None,
        "outcome": outcome, "resume": resume, "sequence": list(sequence), "models": dict(models),
        "ignored_client_sequence": list(ignored) if ignored else None,
        "reasons": reasons or [],
    }
    plan.launches = list(plan.launches or []) + [entrada]   # reasignar: JSON no detecta mutación
    await session.commit()
