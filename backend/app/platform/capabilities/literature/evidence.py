"""Cuenta de evidencia contra los mínimos de la plantilla (SPEC-043 / T31.3, AC5; SPEC-034 AC7, AC16).

Un **único** sitio compone «cuántas fuentes citables y cuántos fragmentos sustantivos hay y
cuántos faltan». Lo usan dos llamadores y no pueden contradecirse:

  - el Investigador, que se abstiene cuando no se alcanzan (`adapters/investigador.py`);
  - la comprobación previa al lanzamiento (`planner/rag_readiness.py`), que lo avisa antes.

Es una función pura, sin red ni LLM: recibe los recuentos y los mínimos
(`research.min_sources`, `research.min_substantive_fragments`).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Mapping, Optional, Set

from app.platform.capabilities.sections import REFERENCES

_PALABRA = re.compile(r"[^\W\d_]{2,}")
#: Palabras mínimas para que un fragmento tenga «texto utilizable» (AC16).
MIN_PALABRAS_SUSTANTIVO = 3


def es_sustantivo(item: Mapping[str, Any]) -> bool:
    """¿El fragmento aporta contenido? No es bibliografía y tiene texto utilizable (AC16)."""
    if item.get("section") == REFERENCES:
        return False
    return len(_PALABRA.findall(item.get("text") or "")) >= MIN_PALABRAS_SUSTANTIVO


def contar_sustantivos(
    fragmentos_por_doc: Mapping[str, Iterable[Mapping[str, Any]]],
    solo_resumen: Optional[Set[str]] = None,
) -> int:
    """Fragmentos sustantivos de las fuentes dadas. Un documento `abstract_only` (AC11) aporta uno
    como máximo, por mucho que se recupere."""
    solo_resumen = solo_resumen or set()
    total = 0
    for doc_id, items in fragmentos_por_doc.items():
        n = sum(1 for i in items if es_sustantivo(i))
        total += min(n, 1) if doc_id in solo_resumen else n
    return total


@dataclass(frozen=True)
class EvidenceAssessment:
    verified_sources: int
    min_sources: int
    substantive_fragments: int
    min_substantive_fragments: int

    @property
    def missing_sources(self) -> int:
        return max(0, self.min_sources - self.verified_sources)

    @property
    def missing_fragments(self) -> int:
        return max(0, self.min_substantive_fragments - self.substantive_fragments)

    @property
    def sources_ok(self) -> bool:
        return self.verified_sources >= self.min_sources

    @property
    def fragments_ok(self) -> bool:
        return self.substantive_fragments >= self.min_substantive_fragments

    @property
    def ok(self) -> bool:
        return self.sources_ok and self.fragments_ok

    @property
    def reason(self) -> Optional[str]:
        """Mismo orden y mismos códigos que la abstención del Investigador: fuentes antes que contenido."""
        if not self.sources_ok:
            return "insufficient_verified_sources"
        if not self.fragments_ok:
            return "insufficient_substantive_content"
        return None


def assess(*, verified_sources: int, substantive_fragments: int,
           min_sources: int, min_substantive_fragments: int) -> EvidenceAssessment:
    return EvidenceAssessment(verified_sources, min_sources, substantive_fragments,
                              min_substantive_fragments)
