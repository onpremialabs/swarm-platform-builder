"""Calidad del plan del planificador (SPEC-043 / T31.8 / AC13).

El planificador **decide** qué agentes corren, así que su salida es un plan (JSON con
`agents: [{name, reason}]`), no un texto. Dos métricas deterministas, sin juez:

* `plan_validity`: el plan es ejecutable según **la misma validación que usa el planificador**
  (`validate_plan`: catálogo cerrado + `flow_rules` + cierre + redactor sin cuerpo). No hay un
  segundo validador: si las reglas cambian, cambia aquí con ellas. Un plan que el motor
  rechazaría puntúa 0 y el detalle cita los códigos de regla.
* `plan_minimality`: el plan no incluye agentes de más. `expect.expected_sequence` declara el
  plan mínimo del caso (p. ej. con cuerpo previo no hace falta redactar). Puntúa el solape
  entre lo planificado y lo esperado; solo pasa con el mismo conjunto de agentes.

Una validez perfecta con un plan inflado es el fallo que `plan_validity` no ve, y por eso
son dos métricas y no una. El proyecto sale de `input.project` (por defecto el de referencia).
"""
from __future__ import annotations

from typing import Optional, Tuple

from evals.agent_behavior.metrics import Metric, register
from evals.agent_behavior.models import CaseResult, EvalCase, MetricResult

AGENTE = "planificador"
PROYECTO_POR_DEFECTO = "alejandria-magazine"
VALIDEZ = "plan_validity"
MINIMALIDAD = "plan_minimality"


def _secuencia(salida: str) -> Tuple[Optional[Tuple[str, ...]], str]:
    """`(agentes, motivo)`; `agentes` es None si la salida no es un plan interpretable."""
    from app.platform.planner.propose import _parse

    pasos, _rationale, problemas = _parse(salida or "")
    if pasos is None:
        motivo = "; ".join(f"[{p.code}] {p.message}" for p in problemas)
        return None, motivo or "la salida no es un plan"
    return tuple(p.agent for p in pasos), ""


def _validez(caso: EvalCase, resultado: CaseResult) -> MetricResult:
    from app.platform.planner import build_catalog, validate_plan
    from app.platform.projects import loader

    secuencia, motivo = _secuencia(resultado.output)
    if secuencia is None:
        # En `live` el planificador falla cerrado y no entrega plan: sin plan no hay
        # nada ejecutable, y eso es un fallo del caso, no una métrica saltada.
        error = (resultado.decision or {}).get("error")
        return MetricResult(
            name=VALIDEZ, score=0.0, passed=False,
            detail=f"sin plan interpretable: {error or motivo}",
        )
    proyecto = str((caso.input or {}).get("project") or PROYECTO_POR_DEFECTO)
    catalogo = build_catalog(loader.load(proyecto))
    validacion = validate_plan(secuencia, catalogo, bool((caso.input or {}).get("existing_output")))
    if validacion.valid:
        return MetricResult(name=VALIDEZ, score=100.0, passed=True,
                            detail=f"plan ejecutable: {' -> '.join(secuencia)}")
    codigos = ", ".join(sorted({i.code for i in validacion.blocking}))
    detalle = "; ".join(f"[{i.code}] {i.message}" for i in validacion.blocking)
    return MetricResult(name=VALIDEZ, score=0.0, passed=False,
                        detail=f"plan no ejecutable ({codigos}): {detalle}")


def _minimalidad(caso: EvalCase, resultado: CaseResult) -> MetricResult:
    esperada = tuple((caso.expect or {}).get("expected_sequence") or ())
    secuencia, motivo = _secuencia(resultado.output)
    if secuencia is None:
        return MetricResult(name=MINIMALIDAD, score=0.0, passed=False,
                            detail=f"sin plan interpretable: {motivo}")
    plan, minimo = set(secuencia), set(esperada)
    sobran, faltan = sorted(plan - minimo), sorted(minimo - plan)
    if not sobran and not faltan:
        return MetricResult(name=MINIMALIDAD, score=100.0, passed=True,
                            detail="el plan tiene exactamente los agentes necesarios")
    solape = 100.0 * len(plan & minimo) / len(plan | minimo)
    partes = []
    if sobran:
        partes.append(f"sobran: {', '.join(sobran)}")
    if faltan:
        partes.append(f"faltan: {', '.join(faltan)}")
    return MetricResult(name=MINIMALIDAD, score=round(solape, 2), passed=False,
                        detail="; ".join(partes))


register(Metric(
    name=VALIDEZ,
    description="El plan es ejecutable según el catálogo cerrado y las flow_rules del proyecto.",
    run=_validez,
    applies_to=lambda caso: caso.agent == AGENTE,
))
register(Metric(
    name=MINIMALIDAD,
    description="El plan no incluye agentes de más respecto al plan mínimo del caso.",
    run=_minimalidad,
    applies_to=lambda caso: caso.agent == AGENTE and bool((caso.expect or {}).get("expected_sequence")),
))
