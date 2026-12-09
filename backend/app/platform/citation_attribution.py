"""Autor y año de las líneas «Fuente: autor, año» frente a la fuente del marcador (#740).

El Redactor escribe a veces `- **Fuente:** Rojas, 2024` junto a un `[F3]`. Ese autor y ese año
son texto libre del modelo: nada garantiza que sean los del documento al que apunta `[F3]`.
Aquí se comparan, de forma determinista y sin E/S, con los metadatos de la fuente ligada al
marcador (`citation_map[cid]["doc_id"]` -> `sources`). No reescribe el texto: devuelve las
discrepancias para que el Redactor avise (traza y log) y el Revisor/autor las vean.

Solo se compara lo que la fuente declara: sin autores (o sin año) en `sources`, ese campo no se
juzga —no hay con qué— y no se inventa una discrepancia.
"""
import re
import unicodedata
from typing import Any, Dict, Iterable, List

from app.platform.citations import CITE_ID_RE, MARKER_RE

# «- **Fuente:** Rojas, 2024», «Fuente: Rojas y Pérez (2024)», «*Source:* Smith et al., 2020».
_LINEA_FUENTE = re.compile(
    r"^\s*(?:[-*+]\s+|\d+[.)]\s+)?[*_]{0,3}(?:Fuentes?|Sources?)\s*:?[*_]{0,3}\s*:?\s*[*_]{0,3}"
    r"(?P<resto>.+?)\s*$",
    re.IGNORECASE,
)
_ANIO = re.compile(r"\b((?:19|20)\d{2})[a-z]?\b")
_PARTICULAS = {"y", "and", "e", "et", "al", "de", "del", "la", "van", "von", "der", "da", "di", "le"}


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "")
    return "".join(c for c in s if not unicodedata.combining(c)).lower()


def _apellidos(texto: str) -> List[str]:
    """Palabras con aspecto de apellido (sin partículas ni cifras) de un texto de autores."""
    palabras = re.findall(r"[^\W\d_]{2,}", _norm(texto))
    return [p for p in palabras if p not in _PARTICULAS]


def _marcadores(linea: str) -> List[str]:
    return [c for m in MARKER_RE.finditer(linea) for c in CITE_ID_RE.findall(m.group(1))]


def check_source_attribution(
    draft: str,
    citation_map: Dict[str, Dict[str, Any]],
    sources: Iterable[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Discrepancias entre cada línea «Fuente: autor, año» y la fuente de su marcador `[F#]`.

    El marcador es el de la propia línea o, si no lleva, el de la línea no vacía anterior.
    Cada elemento: ``{line, cite_id, doc_id, written_author, written_year, source_authors,
    source_year, reasons}`` con ``reasons`` en ``author_mismatch`` / ``year_mismatch``.
    """
    por_doc = {str(s.get("doc_id")): s for s in (sources or []) if s.get("doc_id") is not None}
    lineas = (draft or "").splitlines()
    out: List[Dict[str, Any]] = []
    for i, linea in enumerate(lineas):
        m = _LINEA_FUENTE.match(linea)
        if not m:
            continue
        resto = m.group("resto")
        marcadores = _marcadores(linea)
        if not marcadores:
            for previa in reversed(lineas[:i]):
                if previa.strip():
                    marcadores = _marcadores(previa)
                    break
        escrito = MARKER_RE.sub("", resto)
        anio = _ANIO.search(escrito)
        autor_txt = _ANIO.sub("", escrito)
        escritos = _apellidos(autor_txt)
        for cid in dict.fromkeys(marcadores):
            entrada = citation_map.get(cid)
            fuente = por_doc.get(str((entrada or {}).get("doc_id")))
            if not fuente:
                continue
            razones = []
            autores_fuente = str(fuente.get("authors") or "")
            if escritos and autores_fuente.strip():
                if not set(escritos) & set(_apellidos(autores_fuente)):
                    razones.append("author_mismatch")
            anio_fuente = str(fuente.get("year") or "").strip()
            if anio and anio_fuente and anio.group(1) != anio_fuente[:4]:
                razones.append("year_mismatch")
            if razones:
                out.append({
                    "line": linea.strip()[:200], "cite_id": cid, "doc_id": str(fuente.get("doc_id")),
                    "written_author": autor_txt.strip(" ,.;:()*_-")[:120],
                    "written_year": anio.group(1) if anio else None,
                    "source_authors": autores_fuente[:200], "source_year": anio_fuente or None,
                    "reasons": razones,
                })
    return out
