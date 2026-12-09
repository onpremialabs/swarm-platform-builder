"""Bloque `approval:` de `template.yaml` (SPEC-032 / T20.17, AC18, ADR-0013).

Dos datos, y son del **proyecto**, no del artículo ni de la petición:

  - `allow_self_approval`: si quien lanzó el pipeline puede aprobar y publicar su propio
    artículo (booleano, por defecto `false`).
  - `admin_self_approval` (#757): igual, pero **solo para el rol `admin`** (flujo de una sola
    persona). Redactor y revisor asignado siguen con el 403 aunque sea `true`. Booleano, por
    defecto `false`.

Con `true` solo se levanta el 403 «el propietario no puede aprobar»: el Revisor, la compuerta,
`requires_human_review`, el 409 por texto cambiado o con bloqueantes y el autor responsable
declarado se aplican igual (lo garantiza `approval_denial`, que no lee nada más de aquí).

Se valida **al cargar la plantilla**: un valor que no sea booleano (p. ej. la cadena `"false"`,
que en Python es verdadera) o una clave desconocida es un `TemplateError`, no una autoaprobación
concedida por un error de escritura.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

CLAVES_SOPORTADAS = ("allow_self_approval", "admin_self_approval")


class ApprovalConfigError(ValueError):
    """El bloque `approval:` no es utilizable. El mensaje dice por qué."""


@dataclass(frozen=True)
class ApprovalConfig:
    allow_self_approval: bool = False
    admin_self_approval: bool = False


def parse_approval(crudo: Any) -> ApprovalConfig:
    """Valida el bloque `approval:`. `None` o ausente -> `allow_self_approval: false`."""
    if crudo is None:
        return ApprovalConfig()
    if not isinstance(crudo, dict):
        raise ApprovalConfigError("'approval' debe ser un mapa")
    desconocidas = sorted(set(crudo) - set(CLAVES_SOPORTADAS))
    if desconocidas:
        raise ApprovalConfigError(
            f"'approval' tiene claves que no se reconocen: {', '.join(map(str, desconocidas))} "
            f"(soportadas: {', '.join(CLAVES_SOPORTADAS)})"
        )
    valores = {}
    for clave in CLAVES_SOPORTADAS:
        valor = crudo.get(clave, False)
        if not isinstance(valor, bool):
            raise ApprovalConfigError(f"'approval.{clave}' debe ser true o false, no {valor!r}")
        valores[clave] = valor
    return ApprovalConfig(**valores)
