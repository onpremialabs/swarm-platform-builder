"""Bloque `output:` de `template.yaml` (SPEC-044 / T32.5, AC12).

Declara en qué formatos se exporta el artículo del proyecto y con qué plantilla LaTeX:

    output:
      formats: [html, latex]   # html | latex | pdf | docx
      template: generic        # solo `generic` en la primera entrega

Se valida **al cargar el proyecto**: un valor roto es un `TemplateError`, no un fallo a la hora de
exportar. Mismo patrón que `planner:` (SPEC-043): clave desconocida, tipo erróneo o lista vacía se
rechazan con un mensaje que dice qué falla. `pdf` (T32.6, ADR-0014) es válido: declararlo ofrece la
descarga `.pdf` **si el despliegue tiene motor TeX**; sin motor, el proyecto carga igual y el PDF se
desactiva con aviso en tiempo de ejecución (no es un error de configuración).

Decisión de ubicación: vive junto al cargador (`platform/projects/`) y no en el paquete del
renderizador LaTeX (T32.4), para que validar la plantilla no dependa del renderizador y los dos
puedan evolucionar por separado. T32.7 lee `ProjectPackage.output`.

`docx` (SPEC-039/T27.3) es un formato propio, no derivado de `latex`: el .docx se genera sin LaTeX ni
motor TeX, asi que un proyecto puede ofrecerlo solo. (`zip` y CSL JSON si se derivan de `latex`.)

Sin bloque `output:` se conserva el comportamiento anterior: solo HTML.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Tuple

FORMATOS_SOPORTADOS = ("html", "latex", "pdf", "docx")
FORMATOS_RESERVADOS: Tuple[str, ...] = ()   # ninguno desde T32.6
PLANTILLAS_SOPORTADAS = ("generic",)
CLAVES_SOPORTADAS = ("formats", "template")
DEFAULT_FORMATS: Tuple[str, ...] = ("html",)
DEFAULT_TEMPLATE = "generic"


class OutputConfigError(ValueError):
    """El bloque `output:` no es utilizable. El mensaje dice por qué."""


@dataclass(frozen=True)
class OutputConfig:
    formats: Tuple[str, ...] = DEFAULT_FORMATS
    template: str = DEFAULT_TEMPLATE


def _formatos(crudo: Any) -> Tuple[str, ...]:
    if crudo is None:
        return DEFAULT_FORMATS
    if not isinstance(crudo, list):
        raise OutputConfigError("'output.formats' debe ser una lista de formatos")
    if not crudo:
        raise OutputConfigError(
            f"'output.formats' no puede estar vacía (soportados: {', '.join(FORMATOS_SOPORTADOS)})")
    vistos: list = []
    for formato in crudo:
        if not isinstance(formato, str):
            raise OutputConfigError(f"'output.formats' solo admite textos, no {formato!r}")
        nombre = formato.strip().lower()
        if nombre in FORMATOS_RESERVADOS:
            raise OutputConfigError(
                f"'output.formats': '{nombre}' aún no está disponible (llegará en una segunda "
                f"entrega); por ahora solo {', '.join(FORMATOS_SOPORTADOS)}")
        if nombre not in FORMATOS_SOPORTADOS:
            raise OutputConfigError(
                f"'output.formats': formato desconocido '{formato}' "
                f"(soportados: {', '.join(FORMATOS_SOPORTADOS)})")
        if nombre not in vistos:
            vistos.append(nombre)
    return tuple(vistos)


def _plantilla(crudo: Any) -> str:
    if crudo is None:
        return DEFAULT_TEMPLATE
    if not isinstance(crudo, str):
        raise OutputConfigError(f"'output.template' debe ser un texto, no {crudo!r}")
    if crudo not in PLANTILLAS_SOPORTADAS:
        raise OutputConfigError(
            f"'output.template': plantilla desconocida '{crudo}' "
            f"(soportadas: {', '.join(PLANTILLAS_SOPORTADAS)})")
    return crudo


def parse_output(crudo: Any) -> OutputConfig:
    """Valida el bloque `output:`. `None` o ausente -> solo HTML, plantilla `generic`."""
    if crudo is None:
        return OutputConfig()
    if not isinstance(crudo, dict):
        raise OutputConfigError("'output' debe ser un mapa")
    desconocidas = sorted(set(crudo) - set(CLAVES_SOPORTADAS), key=str)
    if desconocidas:
        raise OutputConfigError(
            f"'output' tiene claves que no se reconocen: {', '.join(map(str, desconocidas))} "
            f"(soportadas: {', '.join(CLAVES_SOPORTADAS)})")
    return OutputConfig(
        formats=_formatos(crudo.get("formats")),
        template=_plantilla(crudo.get("template")),
    )
