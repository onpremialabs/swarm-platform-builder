"""Propuesta del plan por el LLM (SPEC-043 / T31.2, AC1, AC3, AC12).

El planificador **no es un nodo del grafo**: corre antes. Pide al LLM una secuencia
de agentes en JSON, la valida contra el catálogo cerrado y las `flow_rules`
(`validate_plan`, T31.1) y devuelve el plan **sin ejecutar nada**.

Política de fallo, deliberadamente estricta:
  - Plan inválido (JSON roto, esquema incorrecto o reglas incumplidas): **un único
    reintento**, con el motivo del fallo (por regla) en el prompt. Si el segundo
    también es inválido, `PlanProposalError`.
  - LLM caído o sin respuesta: `PlanProposalError` de inmediato (no se reintenta contra
    un servicio que no contesta).
  - **Nunca** se cae a la secuencia por defecto de la plantilla, ni en silencio ni
    como sugerencia: un plan inventado es peor que un error con motivo (como el
    Revisor, SPEC-036 AC2).

Modelo y temperatura salen de la misma cascada que el resto de agentes
(`resolve_agent_model` / `resolve_agent_temperature`); el dispatcher recorta la
temperatura al rango del proveedor. Sin ajuste explícito se usa una temperatura baja.

La persistencia del plan ligada al artículo es de T31.4; aquí solo se propone.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from app.platform.flow_validation import ERROR
from app.platform.llm import call_llm, resolve_agent_model, resolve_agent_temperature
from app.platform.planner.catalog import Catalog
from app.platform.planner.recommend import (
    AgentRecommendation, InstalledModel, recommend_models,
)
from app.platform.planner.validate import PlanIssue, PlanValidation, validate_plan

logger = logging.getLogger(__name__)

#: nombre con el que el planificador se resuelve en la cascada de modelo/temperatura.
PLANNER_AGENT = "planner"
#: temperatura si ningún escalón de la cascada fija una: planificar es decidir, no crear.
DEFAULT_TEMPERATURE = 0.1
MAX_ATTEMPTS = 2  # propuesta inicial + un único reintento

# Códigos de fallo propios del planificador (los de regla vienen de validate.py).
LLM_UNAVAILABLE = "llm_unavailable"
INVALID_JSON = "invalid_json"
INVALID_SCHEMA = "invalid_schema"

#: Esquema JSON que se le pide al modelo (y que se comprueba a mano al recibirlo).
PLAN_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "required": ["agents"],
    "properties": {
        "agents": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["name", "reason"],
                "properties": {"name": {"type": "string"}, "reason": {"type": "string"}},
            },
        },
        "rationale": {"type": "string"},
    },
}


@dataclass(frozen=True)
class PlanStep:
    agent: str
    reason: str

    def as_dict(self) -> Dict[str, str]:
        return {"agent": self.agent, "reason": self.reason}


@dataclass(frozen=True)
class PlanProposal:
    """Un plan **válido** propuesto por el LLM. Aún no se ha ejecutado ni persistido."""
    steps: Tuple[PlanStep, ...]
    rationale: str
    model: str
    attempts: int
    validation: PlanValidation
    #: modelo recomendado por agente (T31.6, AC11); vacío si no se pasaron modelos instalados.
    recommendations: Tuple[AgentRecommendation, ...] = ()

    @property
    def sequence(self) -> Tuple[str, ...]:
        return tuple(s.agent for s in self.steps)

    def as_dict(self) -> Dict[str, Any]:
        return {
            "agents": [s.as_dict() for s in self.steps],
            "rationale": self.rationale,
            "model": self.model,
            "attempts": self.attempts,
            "valid": True,
            "issues": [i.as_dict() for i in self.validation.issues],
            "model_recommendations": [r.as_dict() for r in self.recommendations],
        }


class PlanProposalError(Exception):
    """El planificador no pudo producir un plan válido (falla cerrado, sin plan por defecto)."""

    def __init__(self, reason: str, issues: Sequence[PlanIssue] = (), attempts: int = 0):
        super().__init__(reason)
        self.reason = reason
        self.issues: Tuple[PlanIssue, ...] = tuple(issues)
        self.attempts = attempts

    def as_dict(self) -> Dict[str, Any]:
        return {"valid": False, "error": self.reason, "attempts": self.attempts,
                "issues": [i.as_dict() for i in self.issues]}


# ── Prompt ──────────────────────────────────────────────────────────────────

SYSTEM_PROMPT = (
    "Eres el planificador de un pipeline editorial. Eliges, de un catálogo CERRADO, qué "
    "agentes ejecutar y en qué orden para producir el artículo. No inventes agentes: usa "
    "solo los nombres del catálogo. Respondes ÚNICAMENTE con un objeto JSON, sin texto ni "
    "bloques de código alrededor."
)


def _article_text(article: Mapping[str, Any]) -> str:
    kw = article.get("keywords") or []
    if isinstance(kw, str):
        kw = [kw]
    return "\n".join([
        f"Título: {article.get('title') or ''}",
        f"Enfoque: {article.get('focus') or ''}",
        f"Palabras clave: {', '.join(str(k) for k in kw)}",
        "Cuerpo existente: " + ("sí (ya hay texto redactado)" if article.get("existing_output") else "no"),
    ])


def build_prompt(
    catalog: Catalog, article: Mapping[str, Any], context_hint: Optional[str] = None,
    previous_issues: Sequence[PlanIssue] = (), retry: bool = False,
) -> str:
    agentes = "\n".join(
        f"- {a.name}: {a.description or '(sin descripción)'}"
        + (f" [capacidades: {', '.join(a.capabilities)}]" if a.capabilities else "")
        for a in catalog.agents
    )
    prompt = [
        f"Proyecto: {catalog.project}",
        "Catálogo de agentes (única fuente permitida):\n" + agentes,
        f"Secuencia habitual de la plantilla (solo orientativa): {' -> '.join(catalog.template_sequence)}",
        "Artículo:\n" + _article_text(article),
    ]
    if context_hint:
        prompt.append("Contexto adicional de la persona:\n" + str(context_hint))
    prompt += [
        "Reglas: cada agente aparece como mucho una vez; respeta el orden de dependencias; "
        + (f"el plan termina en '{catalog.closing_agent}'. " if catalog.closing_agent else "")
        + "Da el motivo de cada agente.",
        "Esquema JSON de la respuesta:\n" + json.dumps(PLAN_SCHEMA, ensure_ascii=False),
        'Forma: {"agents": [{"name": "<agente>", "reason": "<motivo>"}], "rationale": "<resumen>"}',
    ]
    if retry:
        motivos = "\n".join(f"- [{i.code}] {i.message}" for i in previous_issues) or "- (sin detalle)"
        prompt.append(
            "Tu propuesta anterior fue RECHAZADA por estos motivos:\n" + motivos
            + "\nCorrígela y responde de nuevo solo con el JSON."
        )
    return "\n\n".join(prompt)


# ── Interpretación de la respuesta ──────────────────────────────────────────

def _bad(code: str, message: str, agents: Tuple[str, ...] = ()) -> List[PlanIssue]:
    return [PlanIssue(code, ERROR, message, agents)]


def _parse(raw: str) -> Tuple[Optional[Tuple[PlanStep, ...]], str, List[PlanIssue]]:
    """`(pasos, rationale, problemas)`. Si hay problemas, `pasos` es None."""
    if not (raw or "").strip():
        return None, "", _bad(INVALID_JSON, "La respuesta del LLM está vacía")
    m = re.search(r"\{.*\}", raw, re.DOTALL)
    if not m:
        return None, "", _bad(INVALID_JSON, "La respuesta no contiene un objeto JSON")
    try:
        data = json.loads(m.group(0))
    except (ValueError, TypeError) as exc:
        return None, "", _bad(INVALID_JSON, f"JSON no válido: {exc}")

    agentes = data.get("agents") if isinstance(data, dict) else None
    if not isinstance(agentes, list):
        return None, "", _bad(INVALID_SCHEMA, "Falta 'agents' (lista de {name, reason})")
    pasos: List[PlanStep] = []
    for i, item in enumerate(agentes):
        nombre = item.get("name") if isinstance(item, dict) else None
        motivo = item.get("reason") if isinstance(item, dict) else None
        if not isinstance(nombre, str) or not nombre.strip():
            return None, "", _bad(INVALID_SCHEMA, f"agents[{i}] no tiene 'name' de texto")
        if not isinstance(motivo, str) or not motivo.strip():
            return None, "", _bad(INVALID_SCHEMA, f"agents[{i}] ('{nombre}') no tiene 'reason' de texto",
                                  (nombre,))
        pasos.append(PlanStep(nombre.strip(), motivo.strip()))
    rationale = data.get("rationale")
    return tuple(pasos), rationale.strip() if isinstance(rationale, str) else "", []


# ── Propuesta ───────────────────────────────────────────────────────────────

async def propose_plan(
    catalog: Catalog,
    article: Mapping[str, Any],
    *,
    context_hint: Optional[str] = None,
    agent_settings: Optional[dict] = None,
    timeout: float = 60.0,
    installed_models: Optional[Sequence[InstalledModel]] = None,
    review_pairs: Sequence[Tuple[str, str]] = (),
) -> PlanProposal:
    """Propone un plan válido para `article` o lanza `PlanProposalError`.

    `article`: `title`, `focus`, `keywords` y `existing_output` (bool; AC4).
    """
    modelo = resolve_agent_model(PLANNER_AGENT, agent_settings)
    temperatura = resolve_agent_temperature(PLANNER_AGENT, agent_settings)
    if temperatura is None:
        temperatura = DEFAULT_TEMPERATURE
    existente = bool(article.get("existing_output"))

    problemas: List[PlanIssue] = []
    for intento in range(1, MAX_ATTEMPTS + 1):
        prompt = build_prompt(catalog, article, context_hint, problemas, retry=intento > 1)
        try:
            raw = await call_llm(
                prompt, model=modelo, system_prompt=SYSTEM_PROMPT, temperature=temperatura,
                timeout=timeout, keep_alive=0,
            )
        except Exception as exc:  # noqa: BLE001 — cualquier fallo del proveedor cierra
            logger.warning("Planificador: el LLM no respondió (intento %d): %s", intento, exc)
            raise PlanProposalError(
                f"El LLM del planificador no respondió: {exc}",
                _bad(LLM_UNAVAILABLE, str(exc)), intento,
            ) from exc

        pasos, rationale, problemas = _parse(raw)
        if pasos is not None:
            validacion = validate_plan([s.agent for s in pasos], catalog, existente)
            if validacion.valid:
                recs = (recommend_models(
                    [s.agent for s in pasos], catalog, installed_models, review_pairs=review_pairs,
                ) if installed_models is not None else ())
                return PlanProposal(pasos, rationale, modelo, intento, validacion, recs)
            problemas = list(validacion.blocking)

    detalle = "; ".join(f"[{i.code}] {i.message}" for i in problemas)
    raise PlanProposalError(
        f"El planificador no produjo un plan válido tras {MAX_ATTEMPTS} intentos: {detalle}",
        problemas, MAX_ATTEMPTS,
    )
