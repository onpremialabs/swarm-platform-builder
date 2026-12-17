"""Sub-preguntas de sección del Investigador (SPEC-034 / T22.17 / AC18).

Recuperar solo por el título trae lo más parecido al tema, no lo que cada sección IMRaD
necesita. Aquí se piden al modelo sub-preguntas por sección (problema, método, resultados,
limitaciones) **solo a partir del título y del enfoque del autor**: nunca del manuscrito ni
del texto de las fuentes, que es contenido no confiable y no debe poder dirigir qué se busca.

Funciones puras y sin red: el prompt, el análisis de la respuesta del modelo (que se trata
como entrada no confiable) y el cálculo de cobertura se prueban sin LLM ni RAG.
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

#: Secciones que se cubren, en el orden en que se priorizan si `max_subqueries` es corto.
SECCIONES = ("problem", "method", "results", "limitations")

#: Nombre legible (es) de cada sección, para mensajes al autor y al Redactor.
ETIQUETAS = {
    "problem": "problema",
    "method": "método",
    "results": "resultados",
    "limitations": "limitaciones",
}

#: Identificador de la consulta por el título, que sigue existiendo además de las sub-preguntas.
TITULO = "title"

_MAX_PREGUNTA = 240

_PLANTILLAS = {
    "problem": "¿Qué problema o brecha de conocimiento abordan las fuentes sobre: {titulo}?",
    "method": "¿Qué método, diseño o datos emplean las fuentes sobre: {titulo}?",
    "results": "¿Qué resultados y hallazgos reportan las fuentes sobre: {titulo}?",
    "limitations": "¿Qué limitaciones y trabajo futuro señalan las fuentes sobre: {titulo}?",
}


def build_prompt(title: str, focus: str, maximo: int) -> str:
    """Prompt para proponer sub-preguntas. Solo recibe título y enfoque del autor."""
    enfoque = (focus or "").strip() or "(sin enfoque indicado)"
    return (
        "Eres un bibliotecario científico. Propón sub-preguntas de búsqueda para encontrar, en "
        "una base de artículos científicos, la evidencia que necesita cada sección de un "
        "artículo con este título y enfoque. Cada sub-pregunta debe poder responderse con el "
        "texto de un artículo (qué problema, qué método, qué resultados reportan las fuentes, "
        "qué limitaciones).\n\n"
        f"TÍTULO: {(title or '').strip()}\n"
        f"ENFOQUE DEL AUTOR: {enfoque}\n\n"
        f"Responde SOLO con un array JSON de como máximo {maximo} objetos "
        '{"section": "problem|method|results|limitations", "question": "...", "translation": "..."}, '
        "donde \"translation\" es la misma pregunta en inglés (en español si la pregunta está en "
        "inglés), porque la biblioteca puede tener fuentes en los dos idiomas; "
        "con al menos una sub-pregunta por sección si el máximo lo permite. Sin explicaciones."
    )


def fallback_questions(title: str) -> Dict[str, str]:
    """Una sub-pregunta determinista por sección, derivada solo del título."""
    titulo = (title or "").strip() or "el tema del artículo"
    return {s: _PLANTILLAS[s].format(titulo=titulo) for s in SECCIONES}


def _items_del_modelo(crudo: Any) -> List[Dict[str, str]]:
    """Extrae `{section, question}` válidos de la respuesta del modelo; lo demás se descarta."""
    if not isinstance(crudo, str):
        return []
    coincidencia = re.search(r"\[.*\]", crudo, re.S)
    if not coincidencia:
        return []
    try:
        datos = json.loads(coincidencia.group(0))
    except (ValueError, TypeError):
        return []
    items: List[Dict[str, str]] = []
    vistos = set()
    for dato in datos if isinstance(datos, list) else []:
        if not isinstance(dato, dict):
            continue
        seccion = str(dato.get("section") or "").strip().lower()
        pregunta = re.sub(r"\s+", " ", str(dato.get("question") or "")).strip()
        if seccion not in SECCIONES or not pregunta:
            continue
        pregunta = pregunta[:_MAX_PREGUNTA]
        clave = (seccion, pregunta.lower())
        if clave in vistos:
            continue
        vistos.add(clave)
        item = {"section": seccion, "question": pregunta}
        traduccion = dato.get("translation")
        if isinstance(traduccion, str) and traduccion.strip():
            item["translation"] = re.sub(r"\s+", " ", traduccion).strip()[:_MAX_PREGUNTA]
        items.append(item)
    return items


def plan(title: str, respuesta_modelo: Optional[str], maximo: int) -> List[Dict[str, str]]:
    """Sub-preguntas finales, acotadas por `maximo` (`research.max_subqueries`).

    Primero una por sección (la del modelo, o la determinista si no propuso ninguna), para
    que un tope corto no deje secciones sin preguntar; después, las demás del modelo.
    Cada elemento: `{id, section, question}` con `id` = `q1`, `q2`, ...
    """
    propuestas = _items_del_modelo(respuesta_modelo)
    respaldo = fallback_questions(title)
    elegidas: List[Dict[str, str]] = []
    for seccion in SECCIONES:
        propia = next((p for p in propuestas if p["section"] == seccion), None)
        elegidas.append(propia or {"section": seccion, "question": respaldo[seccion]})
    restantes = [p for p in propuestas if p not in elegidas]
    elegidas = (elegidas + restantes)[: max(1, int(maximo))]
    return [{"id": f"q{i}", **e} for i, e in enumerate(elegidas, 1)]


def plan_declared(title: str, declaradas: Sequence[Tuple[str, str]], maximo: int) -> List[Dict[str, str]]:
    """Sub-preguntas de un tipo de paper (SPEC-046/AC9): las `(sección, plantilla)` declaradas.

    No las propone el modelo: así ninguna puede salirse de las secciones del tipo. Primero una
    por sección y después las demás, acotadas por `maximo`.
    """
    titulo = (title or "").strip() or "el tema del artículo"
    primeras, resto, vistas = [], [], set()
    for seccion, plantilla in declaradas:
        item = {"section": seccion, "question": plantilla.format(titulo=titulo)}
        (resto if seccion in vistas else primeras).append(item)
        vistas.add(seccion)
    elegidas = (primeras + resto)[: max(1, int(maximo))]
    return [{"id": f"q{i}", **e} for i, e in enumerate(elegidas, 1)]


def build_translation_prompt(preguntas: Sequence[Dict[str, str]]) -> str:
    """Pide solo la traducción de las sub-preguntas declaradas (recuperación bilingüe, #834)."""
    lista = json.dumps([{"id": q["id"], "question": q["question"]} for q in preguntas],
                       ensure_ascii=False)
    return (
        "Traduce cada pregunta de búsqueda al inglés (al español si ya está en inglés).\n\n"
        f"{lista}\n\n"
        'Responde SOLO con un array JSON de objetos {"id": "...", "translation": "..."}. '
        "Sin explicaciones."
    )


def add_translations(preguntas: List[Dict[str, str]], respuesta: Any) -> List[Dict[str, str]]:
    """Añade a cada pregunta la traducción que devolvió el modelo (entrada no confiable)."""
    coincidencia = re.search(r"\[.*\]", respuesta, re.S) if isinstance(respuesta, str) else None
    try:
        datos = json.loads(coincidencia.group(0)) if coincidencia else []
    except (ValueError, TypeError):
        datos = []
    traducciones = {
        d["id"]: re.sub(r"\s+", " ", d["translation"]).strip()[:_MAX_PREGUNTA]
        for d in (datos if isinstance(datos, list) else [])
        if isinstance(d, dict) and isinstance(d.get("id"), str)
        and isinstance(d.get("translation"), str) and d["translation"].strip()
    }
    return [{**q, "translation": traducciones[q["id"]]} if q["id"] in traducciones else q
            for q in preguntas]


def coverage(
    subqueries: List[Dict[str, str]], fragmentos: Iterable[Dict[str, Any]],
    etiquetas: Optional[Mapping[str, str]] = None,
) -> List[Dict[str, Any]]:
    """Cobertura por sección: cuántos fragmentos **sustantivos** llegaron por sus sub-preguntas.

    `fragmentos` son los ya filtrados (citables y sustantivos); cada uno declara en
    `subqueries` los ids que lo recuperaron. Una sección sin ninguno, o sin sub-pregunta
    (el tope la dejó fuera), queda `covered=False`: es lo que se declara «sin cobertura».
    `etiquetas` (sección → nombre) son las secciones a cubrir; sin ellas, las de IMRaD.
    """
    etiquetas = ETIQUETAS if etiquetas is None else etiquetas
    por_id = {q["id"]: q["section"] for q in subqueries}
    cuenta = {s: 0 for s in etiquetas}
    for frag in fragmentos:
        secciones = {por_id[i] for i in (frag.get("subqueries") or []) if i in por_id}
        for seccion in secciones:
            cuenta[seccion] += 1
    return [
        {"section": s, "label": etiquetas[s], "covered": cuenta[s] > 0, "fragments": cuenta[s],
         "queried": any(q["section"] == s for q in subqueries)}
        for s in etiquetas
    ]


def render_gaps(
    cobertura: Iterable[Dict[str, Any]], language: str = "es", *, keep_headings: bool = False,
) -> str:
    """Aviso para el Redactor sobre las secciones sin evidencia sustantiva ('' si no hay)."""
    huecos = [c for c in (cobertura or []) if not c.get("covered")]
    if not huecos:
        return ""
    nombres = ", ".join(c.get("label") or c.get("section") or "?" for c in huecos)
    conservar = ""
    if keep_headings:   # tipos de paper (SPEC-046/AC10): la sección sigue estando
        conservar = (" Keep the heading of each of those sections." if language == "en"
                     else " Mantén el encabezado de cada una de esas secciones.")
    if language == "en":
        return (
            "EVIDENCE WITHOUT COVERAGE (the retrieved sources have no substantive content for: "
            f"{nombres}). Do NOT fill these with your own knowledge: in those parts say, without "
            "inventing data or citations, that the available sources do not provide evidence."
        ) + conservar
    return (
        "EVIDENCIA SIN COBERTURA (las fuentes recuperadas no tienen contenido sustantivo sobre: "
        f"{nombres}). NO rellenes esas partes con tu propio conocimiento: indica en ellas, sin "
        "inventar datos ni citas, que las fuentes disponibles no aportan evidencia."
    ) + conservar
