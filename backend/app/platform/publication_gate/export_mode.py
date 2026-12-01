"""Decide si un artículo puede salir como paquete «final» o solo como borrador
(SPEC-039 / AC4, T27.5).

Una sola comprobación para **todos** los exportadores: las descargas `paper.tex`,
`paper.bib` y `paper.pdf` (SPEC-044) y los futuros `.zip` (T27.1) y `.docx` (T27.3)
la llaman, en vez de reimplementar la regla.

Contrato
--------
`decide_export_mode(status, gate_required, gate)` es **pura**: sin red, sin LLM, sin
base de datos. Devuelve un `ExportMode`:

* `final` si y solo si se cumplen **las dos** condiciones:
  1. una persona aprobó la publicación: `status == ArticleStatus.PUBLISHED`. Ese
     estado solo lo asigna `assign_published` (ADR-0011) tras `approve` o `publish`,
     que exigen aprobación humana; no se inventa ningún estado nuevo;
  2. la compuerta de publicación (SPEC-032) **no tiene bloqueantes vigentes**: si el
     proyecto declara compuerta (`gate_required`), hay informe, describe el texto
     actual (`current`) y `passed`. Un artículo publicado cuyo texto cambió después,
     o cuyo informe tiene bloqueantes, deja de ser final.
* `draft` en cualquier otro caso (borrador, en revisión, aprobado sin publicar,
  rechazado, requiere revisión humana, informe ausente/obsoleto/con bloqueantes).

`reasons` lista, con códigos estables, lo que falta para ser final (vacía si es
final): `not_approved`, `no_gate_report`, `gate_stale`, `gate_blockers`.
Un proyecto sin `gate:` en su plantilla (`gate_required=False`) no tiene compuerta
que incumplir: solo cuenta la aprobación.

No hay forma de **pedir** «final»: el modo sale del estado del artículo, nunca de
un parámetro o cabecera del cliente. Un borrador se exporta solo si el cliente lo
pide explícitamente (`draft=true`) y el resultado lleva la marca de agua «BORRADOR».
"""
from dataclasses import dataclass
from typing import Optional

from app.models.enums import ArticleStatus
from app.platform.publication_gate.decision import GateState

FINAL = "final"
DRAFT = "draft"

#: Motivos por los que un artículo no es final, en el orden en que se muestran.
NOT_APPROVED = "not_approved"
NO_GATE_REPORT = "no_gate_report"
GATE_STALE = "gate_stale"
GATE_BLOCKERS = "gate_blockers"

#: Marca que llevan los borradores exportados (en el .tex, el .bib y, por herencia, el PDF).
DRAFT_LABEL = "BORRADOR"
#: Sufijo del nombre de fichero de un borrador.
DRAFT_SUFFIX = "-borrador"

_MESSAGES = {
    NOT_APPROVED: "el artículo no está aprobado y publicado por una persona",
    NO_GATE_REPORT: "no hay informe de la compuerta de publicación",
    GATE_STALE: "el informe de la compuerta no corresponde al texto actual",
    GATE_BLOCKERS: "la compuerta de publicación tiene bloqueantes",
}


@dataclass(frozen=True)
class ExportMode:
    mode: str
    reasons: tuple = ()

    @property
    def final(self) -> bool:
        return self.mode == FINAL

    @property
    def draft(self) -> bool:
        return self.mode == DRAFT

    def explain(self) -> str:
        """Frase en español con lo que falta, para el 409."""
        return "; ".join(_MESSAGES.get(r, r) for r in self.reasons)


def decide_export_mode(*, status, gate_required: bool, gate: Optional[GateState]) -> ExportMode:
    reasons: list = []
    if status != ArticleStatus.PUBLISHED:
        reasons.append(NOT_APPROVED)
    if gate_required:
        if gate is None:
            reasons.append(NO_GATE_REPORT)
        elif not gate.current:
            reasons.append(GATE_STALE)
        elif not gate.passed:
            reasons.append(GATE_BLOCKERS)
    return ExportMode(mode=DRAFT if reasons else FINAL, reasons=tuple(reasons))
