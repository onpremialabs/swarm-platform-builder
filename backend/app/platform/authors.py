"""Contrato unico de autores en las fuentes (#759).

Una fuente lleva ``authors`` como **una cadena con los autores separados por «;»**
(``"Freeman, Scott; Eddy, Sarah L."``). La coma NO sirve de separador: los nombres
«Apellido, Nombre» ya la usan y BibTeX falla con «Too many commas in name».
Quien produce la cadena (Investigador, descubrimiento, compuerta) usa ``join_authors``;
Al subir un documento sin «;», una unica coma («Prince, Michael») es UN autor
«Apellido, Nombre» (#765); la forma antigua «Smith, Lee» (dos apellidos) se escribe
«Smith; Lee». Con dos o mas comas y sin «;» se mantiene el reparto antiguo por comas.
Quien la consume (``.bib``, CSL-JSON, estilos de cita) lee el «;».
"""
from __future__ import annotations

import re
from typing import Iterable

SEPARATOR = "; "

# Llamadas a la afiliación que arrastra el texto de un PDF: «Virtanen1», «Gommers2, *».
_MARKS = re.compile(r"[\d*†‡§¶]+")
_INITIALS = re.compile(r"(?:[^\W\d_]\.[\s-]*)+")


def join_authors(names: Iterable[object]) -> str:
    """Une los autores con el separador del contrato, sin vacios."""
    return SEPARATOR.join(n for n in (str(x).strip() for x in (names or ())) if n)


def split_authors(text: object) -> list[str]:
    """Autores de una cadena del contrato (separador «;»).

    Las fuentes guardadas antes del contrato separan por comas. Con dos o más comas y sin «;» se
    reparte por comas: como un solo nombre, BibTeX no compila («Too many commas in name»).
    """
    raw = str(text or "")
    if ";" in raw or raw.count(",") < 2:
        return [p.strip() for p in raw.split(";") if p.strip()]
    names: list[str] = []
    for part in raw.split(","):
        name = " ".join(_MARKS.sub("", part).split())
        if not any(c.isalpha() for c in name):
            continue
        # «Smith, J., Doe, A.»: unas iniciales sueltas son del apellido anterior.
        if names and "," not in names[-1] and _INITIALS.fullmatch(name):
            names[-1] = f"{names[-1]}, {name}"
        else:
            names.append(name)
    return names
