"""Mínimos de todo proyecto generado (SPEC-045 / T33.5, AC10, ADR-0015).

Ni el modelo ni la persona pueden quitarlos, y tampoco una edición del catálogo: están en
código, y el catálogo que los relaje no carga.

Tres de ellos los cumple la plataforma para cualquier proyecto y una plantilla no tiene forma
de apagarlos: solo una persona asigna `PUBLISHED` (`publication_gate/decision.py`), cada paso
deja traza y la colección de RAG se deriva del proyecto. Los otros dos dependen de lo que la
plantilla declare, y se comprueban cada vez que se guarda o se carga:

* como máximo `MAX_REVIEW_LOOPS` vueltas de revisión;
* ninguna capacidad con salida a internet, salvo `literature` con compuerta de publicación.
"""
from __future__ import annotations

from typing import Any, Iterable, List

MAX_REVIEW_LOOPS = 3

#: Controles del catálogo que van siempre, sea cual sea el riesgo.
ALWAYS_REQUIRED_CONTROLS = ("human_approval",)

#: Capacidades sin salida a internet. Es una lista de permitidas: una capacidad nueva queda
#: fuera de los proyectos generados hasta que alguien la añada aquí.
OFFLINE_CAPABILITIES = frozenset({"rag", "rag_results", "llm", "llm_stream", "format", "publish"})

#: La única con salida a internet (por `safe_get`), y solo con la compuerta científica.
LITERATURE = "literature"


def forbidden_capabilities(capabilities: Iterable[str], has_gate: bool) -> List[str]:
    """Las de `capabilities` que un proyecto generado no puede tener."""
    allowed = OFFLINE_CAPABILITIES | ({LITERATURE} if has_gate else set())
    return sorted(set(capabilities) - allowed)


def literature_allowed(package: Any) -> bool:
    """¿Puede el proyecto de `package` buscar literatura en internet?

    Los proyectos empaquetados, como siempre; uno generado, solo con compuerta.
    """
    return not package.generated or package.gate is not None


def package_violations(package: Any) -> List[str]:
    """Motivos por los que la plantilla de un proyecto generado no cumple los mínimos."""
    reasons = []
    for agent in package.agents:
        forbidden = forbidden_capabilities(agent.requires, package.gate is not None)
        if forbidden:
            reasons.append(
                f"el agente '{agent.name}' pide capacidades con salida a internet o no "
                f"permitidas: {', '.join(forbidden)}"
            )
    for loop in package.graph.loops:
        if not 0 < loop.max_loops <= MAX_REVIEW_LOOPS:
            reasons.append(
                f"el bucle de '{loop.reviewer}' pide {loop.max_loops} vueltas; "
                f"deben ser entre 1 y {MAX_REVIEW_LOOPS}"
            )
    return reasons
