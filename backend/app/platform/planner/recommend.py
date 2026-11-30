"""Modelo recomendado por agente del plan (SPEC-043 / T31.6, AC11).

El planificador **recomienda**; no instala ni aplica nada. La cascada
`resolve_agent_model` sigue decidiendo qué modelo corre de verdad (SPEC-042 AC8:
solo una sugerencia aceptada llega al perfil del agente).

Contrato mínimo con SPEC-042 (aún Draft), para no depender de su implementación:
  - El perfil de rol de cada agente es `AgentEntry.model_profile` (`reasoning |
    writing | light` o lo que declare el proyecto); un agente sin perfil (p. ej. el
    que no llama al LLM) no recibe modelo y se dice «no usa modelo».
  - Los modelos instalados llegan como `InstalledModel` (nombre, parámetros en
    miles de millones y, si el inventario de SPEC-042 lo sabe, el encaje
    `fits_gpu | fits_partial | fits_cpu | does_not_fit`). Cuando SPEC-042 exista,
    su inventario se adapta a `InstalledModel`; este módulo no lo importa.

Reglas (datos, no una tabla de agentes):
  - Cumple el perfil el modelo que **cabe** (`fits_gpu`, o `fits_partial` solo si
    ningún otro cabe, y se avisa) y alcanza el mínimo de parámetros del perfil si lo
    tiene. Encaje desconocido (`None`) se admite: no se descarta lo que no se sabe.
  - `largest` elige el de más parámetros; `smallest` el más pequeño suficiente.
  - El revisor de un bucle de revisión **no** recibe el modelo del redactor al que
    revisa (SPEC-036 AC3). Si el único candidato es ese, no se recomienda ninguno y
    se explica; nunca se elige uno que no cumple.

Los roles (quién revisa a quién) salen del grafo de la plantilla (`pairs_from_loops`);
el módulo no nombra a ningún agente concreto.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from app.platform.planner.catalog import Catalog

FITS_GPU = "fits_gpu"
FITS_PARTIAL = "fits_partial"
_FITS = (FITS_GPU, FITS_PARTIAL)

# Estados de una recomendación.
RECOMMENDED = "recommended"
NO_MODEL = "no_model"              # el agente no declara perfil: no usa modelo
NO_CANDIDATE = "no_candidate"      # ningún instalado cumple el perfil
DISTINCT_UNMET = "distinct_unmet"  # solo cumple el modelo del redactor


@dataclass(frozen=True)
class InstalledModel:
    name: str
    params_b: Optional[float] = None
    fit: Optional[str] = None


@dataclass(frozen=True)
class ProfileRule:
    """Qué exige un perfil de rol. `prefer`: `largest` | `smallest`."""
    prefer: str = "largest"
    min_params_b: Optional[float] = None


#: Reglas base de SPEC-042 («Recomendación»); un proyecto puede pasar las suyas.
DEFAULT_PROFILE_RULES: Mapping[str, ProfileRule] = {
    "reasoning": ProfileRule("largest"),
    "writing": ProfileRule("largest"),
    "light": ProfileRule("smallest"),
}


@dataclass(frozen=True)
class AgentRecommendation:
    agent: str
    status: str
    model: Optional[str] = None
    model_profile: Optional[str] = None
    reason: str = ""
    warning: Optional[str] = None

    def as_dict(self) -> Dict[str, Any]:
        return {"agent": self.agent, "status": self.status, "model": self.model,
                "model_profile": self.model_profile, "reason": self.reason,
                "warning": self.warning}


def pairs_from_loops(loops: Iterable[Any]) -> Tuple[Tuple[str, str], ...]:
    """`(revisor, redactor)` desde los bucles de revisión de la plantilla (`graph.loops`)."""
    return tuple((lp.reviewer, lp.on_reject) for lp in loops)


def _candidates(rule: ProfileRule, models: Sequence[InstalledModel],
                exclude: frozenset) -> Tuple[List[InstalledModel], bool]:
    """Instalados que cumplen `rule`, sin los de `exclude`. Devuelve `(lista, solo_parcial)`."""
    ok = [m for m in models if m.name not in exclude
          and m.fit in (None, *_FITS)
          and (rule.min_params_b is None or (m.params_b or 0) >= rule.min_params_b)]
    full = [m for m in ok if m.fit != FITS_PARTIAL]
    if full:
        return full, False
    return ok, bool(ok)


def _pick(rule: ProfileRule, cands: List[InstalledModel]) -> InstalledModel:
    def key(m: InstalledModel):
        return (m.params_b if m.params_b is not None else 0.0, m.name)
    return min(cands, key=key) if rule.prefer == "smallest" else max(cands, key=key)


def recommend_models(
    sequence: Sequence[str],
    catalog: Catalog,
    installed: Sequence[InstalledModel],
    *,
    review_pairs: Sequence[Tuple[str, str]] = (),
    rules: Optional[Mapping[str, ProfileRule]] = None,
) -> Tuple[AgentRecommendation, ...]:
    """Una recomendación por agente de `sequence`, en el orden del plan.

    Los redactores se resuelven antes que sus revisores para poder excluir su modelo.
    """
    reglas = dict(DEFAULT_PROFILE_RULES)
    reglas.update(rules or {})
    revisa = {rev: wr for rev, wr in review_pairs}
    elegido: Dict[str, str] = {}
    out: Dict[str, AgentRecommendation] = {}

    def resolver(nombre: str) -> AgentRecommendation:
        entry = catalog.get(nombre)
        perfil = entry.model_profile if entry else None
        if not perfil:
            return AgentRecommendation(nombre, NO_MODEL,
                                       reason="El agente no declara model_profile: no usa modelo.")
        rule = reglas.get(perfil)
        if rule is None:
            return AgentRecommendation(nombre, NO_CANDIDATE, model_profile=perfil,
                                       reason=f"Perfil de modelo desconocido: '{perfil}'.")
        excluir: frozenset = frozenset()
        redactor = revisa.get(nombre)
        if redactor and redactor in elegido:
            excluir = frozenset({elegido[redactor]})
        cands, parcial = _candidates(rule, installed, excluir)
        if not cands:
            base, _ = _candidates(rule, installed, frozenset())
            if excluir and base:
                return AgentRecommendation(
                    nombre, DISTINCT_UNMET, model_profile=perfil,
                    reason=(f"Solo '{base[0].name}' cumple el perfil '{perfil}', pero es el modelo de "
                            f"'{redactor}': el revisor debe usar uno distinto (SPEC-036 AC3). "
                            "Instala otro modelo o declara allow_same_model."))
            return AgentRecommendation(nombre, NO_CANDIDATE, model_profile=perfil,
                                       reason=f"Ningún modelo instalado cumple el perfil '{perfil}'.")
        m = _pick(rule, cands)
        elegido[nombre] = m.name
        motivo = (f"{'Más grande' if rule.prefer == 'largest' else 'Más pequeño suficiente'} "
                  f"que cumple el perfil '{perfil}'")
        if excluir:
            motivo += f", distinto del de '{redactor}'"
        return AgentRecommendation(
            nombre, RECOMMENDED, m.name, perfil, motivo + ".",
            "Solo cabe en parte (CPU/GPU): será más lento." if parcial else None)

    # los redactores (los que algún revisor revisa) primero; el resto, en el orden del plan.
    objetivos = set(revisa.values())
    for nombre in [n for n in sequence if n in objetivos] + [n for n in sequence if n not in objetivos]:
        if nombre not in out:
            out[nombre] = resolver(nombre)
    return tuple(out[n] for n in sequence if n in out)
