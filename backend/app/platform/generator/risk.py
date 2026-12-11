"""Nivel de riesgo de un proyecto generado, con reglas y sin modelo (SPEC-045 / T33.5, AC11).

Entran las respuestas de la persona a tres preguntas; sale un nivel. Las reglas:

* afecta a la salud, los derechos o el dinero de alguien → `high`;
* si no, trata datos personales o se publica fuera del equipo → `medium`;
* si no → `low`.

La persona puede pedir un nivel superior al calculado, nunca uno inferior. El diseño que
propone el modelo no lleva nivel de riesgo: no tiene dónde ponerlo.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Optional, Tuple

from app.platform.generator.catalog import RISK_LEVELS

#: clave de la respuesta → pregunta que se le hace a la persona.
QUESTIONS = {
    "affects_people": "¿El resultado afecta a la salud, los derechos o el dinero de alguien?",
    "personal_data": "¿Trata datos personales?",
    "external_publication": "¿Se publica fuera del equipo?",
}

#: respuesta afirmativa → nivel mínimo que impone.
_FLOOR = {"affects_people": "high", "personal_data": "medium", "external_publication": "medium"}


class RiskError(ValueError):
    """No se puede fijar el nivel de riesgo. `code` dice qué regla se incumple."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class RiskAssessment:
    computed: str                    # el que dan las reglas
    level: str                       # el que se aplica: el calculado o uno superior
    reasons: Tuple[str, ...] = ()    # preguntas respondidas que sí

    def as_dict(self) -> dict:
        return {"computed": self.computed, "level": self.level, "reasons": list(self.reasons)}


def compute_level(answers: Mapping[str, Any]) -> str:
    """Nivel que corresponde a `answers`. Las tres preguntas se responden con sí o no.

    Una respuesta que falta no se supone: es un error.
    """
    if not isinstance(answers, Mapping):
        raise RiskError("invalid_risk_answers", "Las respuestas de riesgo deben ser un mapa")
    unknown = sorted(str(k) for k in set(answers) - set(QUESTIONS))
    if unknown:
        raise RiskError("invalid_risk_answers", f"Respuestas que no se reconocen: {', '.join(unknown)}")
    unanswered = [text for key, text in QUESTIONS.items() if not isinstance(answers.get(key), bool)]
    if unanswered:
        raise RiskError("invalid_risk_answers", f"Falta responder sí o no a: {' '.join(unanswered)}")
    floors = [_FLOOR[key] for key in QUESTIONS if answers[key]]
    return max(floors, key=RISK_LEVELS.index, default=RISK_LEVELS[0])


def assess(answers: Mapping[str, Any], requested: Optional[str] = None) -> RiskAssessment:
    """Nivel a aplicar. `requested`: el que pide la persona, si quiere subirlo."""
    computed = compute_level(answers)
    reasons = tuple(text for key, text in QUESTIONS.items() if answers[key])
    if requested is None:
        return RiskAssessment(computed, computed, reasons)
    if requested not in RISK_LEVELS:
        raise RiskError("unknown_risk_level",
                        f"Nivel de riesgo desconocido {requested!r}: usa {', '.join(RISK_LEVELS)}")
    if RISK_LEVELS.index(requested) < RISK_LEVELS.index(computed):
        raise RiskError("risk_lowered",
                        f"El nivel de riesgo no se puede bajar de '{computed}' a '{requested}'")
    return RiskAssessment(computed, requested, reasons)
