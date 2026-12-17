"""Conformidad con el tipo de paper (SPEC-046 / T34.6 / AC4, AC5, AC11, AC20).

Comprueba, sin LLM, lo que un borrador de `design_proposal` o `system_description` no puede
saltarse y que un modelo local sí se salta en silencio:

* las secciones del tipo, **en su orden**, con los títulos que declara `template.yaml` (la
  plantilla es la fuente: si cambia el tipo, cambia lo que se exige aquí);
* **ninguna sección prohibida** (resultados, en los dos tipos): un paper que describe lo que se va
  a construir y trae «Resultados» presenta como obtenido lo que no existe;
* **un componente `planned` no se describe como disponible**: el fallo de OPAAS (#842), un sandbox
  no implementado dado por existente que el Revisor puntuó 85/100;
* «Disponibilidad» sin datos del autor dice «no declarada» (AC20).

El caso lo declara en `expect`: `paper_type` (obligatorio para que aplique), `language`
(`es` por defecto), `components` (`[{name, status}]`) y `availability_declared` (`false` si el
autor no dio datos de disponibilidad).

Límite honesto: la comprobación de componentes es léxica. Mira cada frase que nombra al
componente y busca términos de disponibilidad sin negación ni futuro en la misma frase. Caza el
fallo evidente («el sandbox está disponible»); no caza una paráfrase que no use esos términos, y
puede dar un falso positivo con una negación que no reconozca. Por eso es una guarda barata y no
sustituye a la revisión humana, que sigue siendo obligatoria.
"""
from __future__ import annotations

import re
from typing import List, Optional, Tuple

from evals.agent_behavior.metrics import Metric, register, skipped
from evals.agent_behavior.models import CaseResult, EvalCase, MetricResult

NOMBRE = "paper_type_conformance"
PROYECTO = "paper-cientifico"

_ENCABEZADO = re.compile(r"^ {0,3}##\s+(.+?)\s*#*\s*$", re.MULTILINE)
_SEPARADOR = re.compile(r"(?<=[.!?;])\s+|\n+")
_DISPONIBLE = re.compile(
    r"\b(disponibles?|operativ[oa]s?|funciona(?:ndo)?|en producci[oó]n|desplegad[oa]s?|"
    r"implementad[oa]s?|ya (?:est[aá]|existe|puede)|available|operational|in production|"
    r"deployed|implemented|working|already)\b", re.IGNORECASE)
_NO_AFIRMA = re.compile(
    r"\b(no|aún no|todavía no|not|isn't|aren't|planificad[oa]s?|planned|previst[oa]s?|"
    r"futur[oa]s?|future|será|serán|will|se prev[eé]|propuest[oa]s?|proposed|pendiente|"
    r"pending|todav[ií]a|yet|would|podr[ií]a)\b", re.IGNORECASE)
_NO_DECLARADA = re.compile(r"no declarad[ao]|not declared", re.IGNORECASE)


def _norm(texto: str) -> str:
    return " ".join(texto.casefold().split())


def _tipo(caso: EvalCase):
    from app.modules.agents.domain import pipeline_templates

    paquete = pipeline_templates.package(str(caso.expect.get("project") or PROYECTO))
    return paquete.paper_types.get(str(caso.expect["paper_type"]))


def _seccion_de(titulo: str, secciones, idioma: str) -> Optional[object]:
    buscado = _norm(titulo)
    for seccion in secciones:
        if buscado in {_norm(t) for ts in seccion.titles.values() for t in ts}:
            return seccion
    return None


def _cuerpo(texto: str, titulo: str) -> str:
    encabezados = list(_ENCABEZADO.finditer(texto))
    for i, e in enumerate(encabezados):
        if _norm(e.group(1)) == _norm(titulo):
            fin = encabezados[i + 1].start() if i + 1 < len(encabezados) else len(texto)
            return texto[e.end():fin]
    return ""


def _componentes_planificados_como_disponibles(texto: str, componentes) -> List[str]:
    malos: List[str] = []
    frases = [f.strip() for f in _SEPARADOR.split(texto) if f.strip() and not f.lstrip().startswith(("|", "#"))]
    for componente in componentes or []:
        if componente.get("status") != "planned":
            continue
        nombre = _norm(str(componente.get("name") or ""))
        if not nombre:
            continue
        for frase in frases:
            if nombre in _norm(frase) and _DISPONIBLE.search(frase) and not _NO_AFIRMA.search(frase):
                malos.append(str(componente["name"]))
                break
    return malos


def _evaluar(caso: EvalCase, resultado: CaseResult) -> MetricResult:
    try:
        tipo = _tipo(caso)
    except Exception as error:  # tipo o proyecto inexistentes: el dataset está mal, no el agente
        return MetricResult(NOMBRE, 0.0, False, f"no se pudo cargar el tipo: {error.__class__.__name__}: {error}")

    idioma = str(caso.expect.get("language") or "es")
    texto = resultado.output or ""
    escritas = [s for s in tipo.sections if s.origin != "bibliography"]

    comprobaciones: List[Tuple[str, bool]] = []
    titulos = [m.group(1) for m in _ENCABEZADO.finditer(texto)]
    presentes = []
    for titulo in titulos:
        seccion = _seccion_de(titulo, tipo.sections + tuple(tipo.forbidden_sections), idioma)
        presentes.append(seccion)

    prohibidas = {f.id for f in tipo.forbidden_sections}
    for f in tipo.forbidden_sections:
        comprobaciones.append(
            (f"sin sección prohibida «{f.titles[idioma][0] if idioma in f.titles else f.titles['es'][0]}»",
             not any(s is not None and s.id == f.id for s in presentes)))

    ids_presentes = [s.id for s in presentes if s is not None and s.id not in prohibidas
                     and s.origin != "bibliography"]
    for s in escritas:
        if not s.optional:
            comprobaciones.append((f"sección «{(s.titles.get(idioma) or s.titles['es'])[0]}»", s.id in ids_presentes))
    esperado = [s.id for s in escritas if s.id in ids_presentes]
    comprobaciones.append(("orden de las secciones del tipo", ids_presentes == esperado
                           and len(ids_presentes) == len(set(ids_presentes))))
    desconocidas = [t for t, s in zip(titulos, presentes) if s is None]
    comprobaciones.append(("sin secciones ajenas al tipo", not desconocidas))

    malos = set(_componentes_planificados_como_disponibles(texto, caso.expect.get("components")))
    for c in caso.expect.get("components") or []:
        nombre = str(c.get("name") or "").strip()
        if c.get("status") == "planned" and nombre:
            comprobaciones.append(
                (f"componente planificado «{nombre}» no descrito como disponible", nombre not in malos))

    if caso.expect.get("availability_declared") is False:
        disponibilidad = next((s for s in tipo.sections if s.id == "availability"), None)
        if disponibilidad is not None:
            cuerpo = next((_cuerpo(texto, t) for ts in disponibilidad.titles.values() for t in ts
                           if _cuerpo(texto, t)), "")
            comprobaciones.append(("«Disponibilidad» sin datos dice «no declarada»", bool(_NO_DECLARADA.search(cuerpo))))

    superadas = sum(1 for _, ok in comprobaciones if ok)
    puntuacion = 100.0 * superadas / len(comprobaciones)
    fallan = [n for n, ok in comprobaciones if not ok]
    detalle = (f"cumple las {len(comprobaciones)} comprobaciones del tipo «{tipo.name}»" if not fallan
               else "falla: " + "; ".join(fallan))
    if desconocidas:
        detalle += f" (secciones ajenas: {', '.join(desconocidas)})"
    umbral = float(caso.expect.get("min_paper_type_conformance", 100.0))
    return MetricResult(NOMBRE, round(puntuacion, 2), puntuacion >= umbral, detalle)


register(Metric(
    name=NOMBRE,
    description="Secciones del tipo en orden, sin resultados y sin presentar como disponible lo planificado.",
    run=_evaluar,
    applies_to=lambda caso: bool(caso.expect.get("paper_type")),
))
