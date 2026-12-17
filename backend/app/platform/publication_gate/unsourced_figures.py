"""Cifras sin origen (SPEC-046 / T34.9, AC17).

Determinista y sin LLM. Bloquea cada cifra del cuerpo que no aparece en ninguno de sus orígenes:

* la propuesta del autor (`articles.proposal_text`),
* el título del artículo y la descripción que la persona escribió al ejecutar,
* la lista de componentes declarada,
* las tablas confirmadas del autor (punto de extensión: `register_origin_provider`, T34.8/#859),
* el fragmento de la cita que acompaña a la frase (`citation_links.excerpt`).

Qué es una cifra y qué no se examina lo fija `platform/figures.py` (compartido con SPEC-033/T21.6:
allí el origen será otro —el identificador del log, solo en Resultados— y la regla la escribe
esa tarea). Aquí no se nombra ningún tipo de paper: la compuerta activa el criterio solo para
los tipos que declaran `unsourced_figures: true` en `template.yaml`.

El informe lista cada aparición con su frase, su línea y su posición; es un hallazgo que la persona
corrige citando la fuente o cambiando la frase.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from typing import Any, Callable, Iterable, List, Optional, Sequence

from app.platform.figures import Figure, figures, origin_forms
from app.platform.publication_gate.types import CriterionResult, CriterionStatus

CRITERION = "unsourced_figures"

#: Quien aporte textos de origen se registra aquí: `provider(article) -> iterable de textos`.
#: Las tablas del autor confirmadas (T34.8) se añadirán con esto, sin tocar la compuerta.
OriginProvider = Callable[[Any], Iterable[Optional[str]]]
_PROVIDERS: List[OriginProvider] = []


def register_origin_provider(provider: OriginProvider) -> None:
    """Añade un proveedor de textos de origen. Idempotente."""
    if provider not in _PROVIDERS:
        _PROVIDERS.append(provider)


def origin_texts(article: Any) -> List[str]:
    """Textos que valen como origen de una cifra, sacados del artículo."""
    texts: List[Optional[str]] = [
        getattr(article, "title", None),
        getattr(article, "run_description", None),
        getattr(article, "proposal_text", None),
    ]
    for c in getattr(article, "components", None) or []:
        if isinstance(c, dict):
            texts.append(str(c.get("name") or ""))
    for provider in _PROVIDERS:
        texts.extend(provider(article) or [])
    return [t for t in texts if t]


def origins_sha256(article: Any) -> str:
    """Huella de los orígenes del artículo: si cambian, el informe de cifras ya no describe nada."""
    return hashlib.sha256("\x1e".join(origin_texts(article)).encode("utf-8")).hexdigest()


def _plain(text: str) -> str:
    t = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    t = re.sub(r"\[\s*f\d+(?:\s*[,;]\s*f\d+)*\s*\]|[*_`|]", " ", t)
    return " ".join(re.sub(r"[^a-z0-9% ]+", " ", t).split())


def _accompanies(sentence: str, claim: str) -> bool:
    """¿La cita de esta frase es la de `claim`? La frase citada se guarda recortada."""
    s, c = _plain(sentence), _plain(claim)
    return bool(s) and bool(c) and (c in s or s in c or c[:40] in s)


def _cited_forms(figure: Figure, citations: Sequence[Any]) -> bool:
    for link in citations or []:
        if _accompanies(figure.sentence, getattr(link, "claim", "") or "") and (
            figure.canon & origin_forms([getattr(link, "excerpt", "")])
        ):
            return True
    return False


def check_unsourced_figures(
    text: str, origins: Optional[Sequence[str]], citations: Optional[Sequence[Any]] = None,
) -> CriterionResult:
    """Cada cifra del cuerpo debe estar en un origen. `origins=None`: no se pudieron reunir."""
    if origins is None:
        return CriterionResult(
            CRITERION, CriterionStatus.NOT_VERIFIED, [{"problem": "origins_unavailable"}]
        )
    known = origin_forms(origins)
    found = figures(text)
    unsourced = [
        f for f in found if not (f.canon & known) and not _cited_forms(f, citations or [])
    ]
    evidence = [
        {"figure": f.text, "sentence": f.sentence, "line": f.line, "offset": f.offset}
        for f in unsourced
    ]
    status = CriterionStatus.FAILED if unsourced else CriterionStatus.PASSED
    return CriterionResult(CRITERION, status, evidence)
