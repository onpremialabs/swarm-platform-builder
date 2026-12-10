"""CSL JSON de la biblioteca verificada (SPEC-039 / T27.2).

Misma fuente que el ``.bib``: ``LatexExport.references`` (las referencias que pasaron
``reference_existence``, ya sin incompletas ni duplicadas). Aqui no se decide que es verificado
ni se vuelve a leer la compuerta: un solo camino, dos serializaciones.

* Determinista: orden por numero de referencia, claves ordenadas, sin fechas ni ids de ejecucion.
* ``id`` = la clave BibTeX (``ref<n>``), asi que ``.bib``, ``.tex`` y CSL se corresponden.
* Es JSON: un titulo hostil (``\\input``, llaves, ``@``, comillas, unicode) viaja como dato y lo
  escapa el serializador; solo se descartan los caracteres de control.
* En un borrador cada item lleva ``note: "BORRADOR ..."``, porque un CSL JSON no admite
  comentarios y el nombre del fichero no basta si alguien lo renombra.
* Un nombre solo se parte en ``family``/``given`` si lo que sigue a la coma son iniciales; la lista
  de apellidos que a veces deja el resolver ("Smith, Jones") se queda como ``literal``: no se
  inventa una estructura que la fuente no tiene.
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Tuple

from app.modules.agents.adapters.paper_latex import cite_key
from app.platform.authors import split_authors
from app.platform.citation_style import _val
from app.platform.publication_gate.export_mode import DRAFT_LABEL

_CONTROL_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
_INITIALS_RE = re.compile(r"^(?:[^\W\d_]\.?[\s-]*)+$", re.UNICODE)
_URL_BAD_RE = re.compile(r"[\s<>\"\\{}]")


def _clean(text: str) -> str:
    return _CONTROL_RE.sub("", text or "").strip()


def _name(raw: str) -> Optional[Dict[str, str]]:
    raw = _clean(raw)
    if not raw:
        return None
    if raw.count(",") == 1:
        family, given = (p.strip() for p in raw.split(","))
        if family and given and _INITIALS_RE.fullmatch(given):
            return {"family": family, "given": given}
    return {"literal": raw}


def _item(n: int, s: Dict[str, Any], draft: bool) -> Dict[str, Any]:
    journal = _clean(_val(s, "journal"))
    item: Dict[str, Any] = {
        "id": cite_key(n),
        "type": "article-journal" if journal else "document",
        "title": _clean(_val(s, "title")) or "Documento sin título",
    }
    authors = [a for a in (_name(p) for p in split_authors(_val(s, "authors"))) if a]
    if authors:
        item["author"] = authors
    if journal:
        item["container-title"] = journal
    ym = re.search(r"(?<!\d)(\d{4})(?!\d)", _val(s, "year"))
    if ym:
        item["issued"] = {"date-parts": [[int(ym.group(1))]]}
    doi = _clean(_val(s, "doi"))
    if doi and not _URL_BAD_RE.search(doi):
        item["DOI"] = doi
    url = _clean(_val(s, "url"))
    if url.lower().startswith(("http://", "https://")) and not _URL_BAD_RE.search(url):
        item["URL"] = url
    if draft:
        item["note"] = f"{DRAFT_LABEL} - bibliografia de un articulo no aprobado; no es la version final."
    return item


def references_to_csl(references: List[Tuple[int, Dict[str, Any]]], *, draft: bool = False) -> str:
    """CSL JSON (lista de items) de ``LatexExport.references``. Mismo ``references`` -> mismos bytes."""
    items = [_item(n, s, draft) for n, s in sorted(references, key=lambda r: r[0])]
    return json.dumps(items, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
