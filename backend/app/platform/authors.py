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

from typing import Iterable

SEPARATOR = "; "


def join_authors(names: Iterable[object]) -> str:
    """Une los autores con el separador del contrato, sin vacios."""
    return SEPARATOR.join(n for n in (str(x).strip() for x in (names or ())) if n)


def split_authors(text: object) -> list[str]:
    """Autores de una cadena del contrato (separador «;»)."""
    return [p.strip() for p in str(text or "").split(";") if p.strip()]
