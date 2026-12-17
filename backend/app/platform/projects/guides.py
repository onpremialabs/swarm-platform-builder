"""Guías de reporte y flujo precargado de una plantilla de proyecto (SPEC-039 / T27.6 / AC7).

Una guía de reporte (CONSORT, PRISMA, STROBE…) es un dato del proyecto: su nombre, el tipo
de estudio al que aplica y la estructura **por secciones** de la guía oficial. No se
transcriben ítems —la guía oficial es la fuente—, y por eso este módulo no los admite.

Se validan al cargar la plantilla (un agente destino que no existe es error al cargar, no a
mitad de la ejecución). También construye el flujo guardado que el Flow Designer muestra al
crear un proyecto desde la plantilla.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Tuple


class GuidesConfigError(ValueError):
    """El bloque `reporting_guides` de la plantilla no es utilizable."""


@dataclass(frozen=True)
class ReportingGuide:
    id: str
    name: str
    study_type: str
    #: ids de tipo de estudio a los que aplica (T21.2 / SPEC-033 AC2); lo que el autor elige.
    study_types: Tuple[str, ...]
    reference: str
    sections: Tuple[str, ...]
    agents: Tuple[str, ...]


_ID = re.compile(r"^[a-z0-9][a-z0-9_-]*$")


@dataclass(frozen=True)
class GuideItem:
    """Unidad de la guía que se asocia a un artículo: un grupo de ítems de la guía oficial.

    Es la **sección** de la guía (no se transcriben los ítems de la guía oficial); `ref` es
    estable (`<guía>:<sección>`) para que la compuerta (T21.6) mida cobertura por ella.
    """
    guide_id: str
    section: str
    ref: str


def _texto(crudo: Dict[str, Any], clave: str, donde: str) -> str:
    valor = crudo.get(clave)
    if not isinstance(valor, str) or not valor.strip():
        raise GuidesConfigError(f"{donde}: falta '{clave}'")
    return valor.strip()


def parse_guides(crudo: Any, agentes: Iterable[str]) -> Tuple[ReportingGuide, ...]:
    """Valida `reporting_guides:`. Sin bloque, ninguna guía."""
    if crudo is None:
        return ()
    if not isinstance(crudo, list):
        raise GuidesConfigError("'reporting_guides' debe ser una lista")
    declarados = set(agentes)
    guias: List[ReportingGuide] = []
    vistos: set[str] = set()
    for indice, entrada in enumerate(crudo):
        donde = f"reporting_guides[{indice}]"
        if not isinstance(entrada, dict):
            raise GuidesConfigError(f"{donde} no es un mapa")
        gid = _texto(entrada, "id", donde)
        if gid in vistos:
            raise GuidesConfigError(f"{donde}: la guía '{gid}' está declarada dos veces")
        vistos.add(gid)
        secciones = entrada.get("sections")
        if (not isinstance(secciones, list) or not secciones
                or not all(isinstance(s, str) and s.strip() for s in secciones)):
            raise GuidesConfigError(f"{donde}: 'sections' debe ser una lista no vacía de textos")
        tipos = entrada.get("study_types")
        if (not isinstance(tipos, list) or not tipos
                or not all(isinstance(t, str) and _ID.match(t) for t in tipos)
                or len(set(tipos)) != len(tipos)):
            raise GuidesConfigError(
                f"{donde}: 'study_types' debe ser una lista no vacía, sin repetidos, de ids "
                "en minúsculas (a-z, 0-9, _ y -)"
            )
        secciones = [s.strip() for s in secciones]
        if len(set(secciones)) != len(secciones):
            raise GuidesConfigError(f"{donde}: 'sections' tiene secciones repetidas")
        destino = entrada.get("agents") or []
        if not isinstance(destino, list) or not destino:
            raise GuidesConfigError(f"{donde}: 'agents' debe nombrar al menos un agente")
        for agente in destino:
            if agente not in declarados:
                raise GuidesConfigError(
                    f"{donde}: 'agents' nombra a '{agente}', que no está declarado en 'agents'"
                )
        guias.append(ReportingGuide(
            id=gid,
            name=_texto(entrada, "name", donde),
            study_type=_texto(entrada, "study_type", donde),
            study_types=tuple(tipos),
            reference=_texto(entrada, "reference", donde),
            sections=tuple(secciones),
            agents=tuple(destino),
        ))
    return tuple(guias)


def study_type_options(guias: Iterable[ReportingGuide]) -> Tuple[str, ...]:
    """Tipos de estudio que el catálogo sabe ofrecer, en orden de declaración y sin repetir."""
    vistos: List[str] = []
    for g in guias:
        vistos.extend(t for t in g.study_types if t not in vistos)
    return tuple(vistos)


def guides_for_study_type(guias: Iterable[ReportingGuide], study_type: str) -> Tuple[ReportingGuide, ...]:
    """Solo las guías aplicables al tipo de estudio elegido; `()` si ninguna (o id desconocido)."""
    return tuple(g for g in guias if study_type in g.study_types)


def items_of(guia: ReportingGuide) -> Tuple[GuideItem, ...]:
    """Los ítems (grupos de la guía) que quedan asociados al artículo al elegir `guia`."""
    return tuple(GuideItem(guia.id, sec, f"{guia.id}:{sec}") for sec in guia.sections)


def render_for_agent(guias: Iterable[ReportingGuide], agente: str) -> str:
    """Bloque Markdown con las guías que le tocan a `agente`; vacío si ninguna."""
    suyas = [g for g in guias if agente in g.agents]
    if not suyas:
        return ""
    lineas = [
        "## Guías de reporte del proyecto",
        "Usa la guía que corresponda al tipo de estudio. Aquí solo va su estructura por "
        "secciones; los ítems son los de la guía oficial (enlazada), no los inventes.",
        "",
    ]
    for g in suyas:
        lineas.append(f"- **{g.name}** — {g.study_type}. Secciones: {', '.join(g.sections)}. "
                      f"Guía oficial: {g.reference}")
    return "\n".join(lineas) + "\n"


def preloaded_flow(paquete) -> Dict[str, Any]:
    """Flujo guardado (nodos, aristas, secuencia) que sale de `graph.sequence` de la plantilla.

    Mismo formato que los flujos que guarda el Flow Designer: `type: agent`, `data.agentId`.
    """
    secuencia = list(paquete.graph.sequence)
    nodos = [
        {"id": f"node-{agente}", "type": "agent", "position": {"x": 260 * i, "y": 0},
         "data": {"agentId": agente, "label": agente.replace("-", " ").title()}}
        for i, agente in enumerate(secuencia)
    ]
    aristas = [
        {"id": f"edge-{i + 1}", "source": f"node-{a}", "target": f"node-{b}", "animated": True}
        for i, (a, b) in enumerate(zip(secuencia, secuencia[1:]))
    ]
    return {"name": f"Flujo {paquete.name}", "nodes": nodos, "edges": aristas,
            "flow_sequence": secuencia}
