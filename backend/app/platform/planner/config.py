"""Bloque `planner:` de `template.yaml` (SPEC-043 / T31.9, AC14).

El agente conversacional de contexto tiene un **tope de turnos** y una **caducidad**, y los dos
son datos de la plantilla del proyecto, no constantes del código ni algo que mande el cliente:

  - `context_max_turns`: máximo de mensajes de la persona por conversación (entero >= 1, por
    defecto 8). Agotado sin contexto válido, la conversación termina con error y motivo.
  - `context_ttl_minutes`: minutos de inactividad tras los que una conversación abierta caduca
    (entero >= 1, por defecto 60).

Se valida **al cargar la plantilla**: un valor roto es un `TemplateError`, no un fallo a mitad
del diálogo. Una clave desconocida se rechaza para que un error de escritura no pase en silencio.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

CLAVES_SOPORTADAS = ("context_max_turns", "context_ttl_minutes")
DEFAULT_CONTEXT_MAX_TURNS = 8
DEFAULT_CONTEXT_TTL_MINUTES = 60


class PlannerConfigError(ValueError):
    """El bloque `planner:` no es utilizable. El mensaje dice por qué."""


@dataclass(frozen=True)
class PlannerConfig:
    context_max_turns: int = DEFAULT_CONTEXT_MAX_TURNS
    context_ttl_minutes: int = DEFAULT_CONTEXT_TTL_MINUTES


def _entero_minimo_1(clave: str, crudo: Any, defecto: int) -> int:
    if crudo is None:
        return defecto
    # `bool` es un `int` en Python: `true` no es un número.
    if isinstance(crudo, bool) or not isinstance(crudo, int) or crudo < 1:
        raise PlannerConfigError(f"'planner.{clave}' debe ser un entero >= 1, no {crudo!r}")
    return crudo


def parse_planner(crudo: Any) -> PlannerConfig:
    """Valida el bloque `planner:`. `None` o ausente -> valores por defecto."""
    if crudo is None:
        return PlannerConfig()
    if not isinstance(crudo, dict):
        raise PlannerConfigError("'planner' debe ser un mapa")
    desconocidas = sorted(set(crudo) - set(CLAVES_SOPORTADAS))
    if desconocidas:
        raise PlannerConfigError(
            f"'planner' tiene claves que no se reconocen: {', '.join(map(str, desconocidas))} "
            f"(soportadas: {', '.join(CLAVES_SOPORTADAS)})"
        )
    return PlannerConfig(
        context_max_turns=_entero_minimo_1(
            "context_max_turns", crudo.get("context_max_turns"), DEFAULT_CONTEXT_MAX_TURNS),
        context_ttl_minutes=_entero_minimo_1(
            "context_ttl_minutes", crudo.get("context_ttl_minutes"), DEFAULT_CONTEXT_TTL_MINUTES),
    )
