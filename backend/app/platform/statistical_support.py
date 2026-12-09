"""Cifras y significación estadística del borrador frente a los fragmentos citados (#749).

Con fuentes que solo dan porcentajes y medias, el Redactor escribió en cada estudio «La diferencia
fue estadísticamente significativa (p < 0.05)»: ninguna fuente lo decía, el Revisor aprobó y la
compuerta de soporte de citas lo dejó en `not_verified` sin señalar qué era. Aquí se comprueba, de
forma determinista y sin E/S ni LLM, lo que sí se puede comprobar: si lo que el texto afirma
**numéricamente** aparece en la evidencia.

Por cada frase del borrador se miran tres cosas, contra los fragmentos que esa frase cita (`[F#]`)
o, si no cita ninguno, contra todos los disponibles:

* `p_value`: un valor p (`p < 0.05`, `p = ,03`) que no está en la evidencia.
* `significance_claim`: «estadísticamente significativo» / «statistically significant» sin que la
  evidencia hable de significación ni traiga un valor p.
* `number`: un porcentaje, un decimal o un entero de 10 o más que no figura en la evidencia. Los
  años, los marcadores `[F#]` y la numeración de listas/encabezados no cuentan.

No reescribe el texto ni bloquea: devuelve los hallazgos para la traza y el log, como
`citation_attribution` (#740). Es heurístico —un número escrito con otro formato o derivado
(un cálculo del autor) puede salir como hallazgo—, por eso es un aviso.
"""
import re
import unicodedata
from typing import Any, Dict, Iterable, List, Optional

from app.platform.citations import CITE_ID_RE, MARKER_RE, fragment_id

_P_VALOR = re.compile(r"\bp\s*(?:[<>=≤≥]|&lt;|&gt;)\s*=?\s*(\d*[.,]\d+|\d+)", re.IGNORECASE)
_SIGNIFICACION = re.compile(
    r"estad[ií]sticamente\s+significativ|statistically\s+significant|"
    r"(?:no\s+)?(?:fue|es|son|fueron|was|were|is|are)\s+significativ|"
    r"significan(?:t|cia)\b|significativ",
    re.IGNORECASE,
)
_NUMERO = re.compile(r"(?<![\w.,])(\d+(?:[.,]\d+)?)(\s*%)?(?![\w])")
_ANIO = re.compile(r"^(?:19|20)\d{2}$")
_FRASES = re.compile(r"(?<=[.!?])\s+|\n+")
_NUMERACION = re.compile(r"^\s*(?:#{1,6}\s*)?(?:[-*+]\s+)?\d+(?:\.\d+)*[.)]?\s+")


def _norm(num: str) -> str:
    """`1,10` y `1.1` son la misma cifra; `0.050` y `0.05` también; `,05` es `0.05`."""
    n = num.replace(",", ".")
    if "." in n:
        n = n.rstrip("0").rstrip(".")
    return "0" + n if n.startswith(".") else n


def _plano(texto: str) -> str:
    return unicodedata.normalize("NFKC", texto or "")


def _p_valores(texto: str) -> set:
    return {_norm(m.group(1)) for m in _P_VALOR.finditer(texto)}


def _numeros(texto: str) -> set:
    out = set()
    for m in _NUMERO.finditer(texto):
        bruto, pct = m.group(1), m.group(2)
        if _ANIO.match(bruto):
            continue
        es_decimal = bool(re.search(r"[.,]", bruto))
        if not (pct or es_decimal or int(bruto) >= 10):
            continue
        out.add(_norm(bruto))
    return out


def _sin_marcadores(frase: str) -> str:
    return _NUMERACION.sub("", MARKER_RE.sub(" ", frase), count=1)


def check_statistical_support(
    draft: str,
    citation_map: Dict[str, Dict[str, Any]],
    fragments: Optional[Iterable[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Hallazgos `{sentence, kind, value, cited, scope}` de cifras sin respaldo en la evidencia.

    `citation_map`: `cite_id -> entrada` (con `fragment_id` y `extract`); `fragments`: los
    resultados recuperados (con `text` completo), para no comparar solo contra el extracto.
    """
    por_fid = {str(fragment_id(f) or ""): (f.get("text") or "") for f in (fragments or [])}
    textos: Dict[str, str] = {}
    for cid, e in (citation_map or {}).items():
        textos[cid] = _plano(por_fid.get(str(e.get("fragment_id") or "")) or e.get("extract") or "")
    todo = " ".join(textos.values() or [_plano(t) for t in por_fid.values()])

    hallazgos: List[Dict[str, Any]] = []
    for frase in _FRASES.split(draft or ""):
        frase = frase.strip()
        if not frase:
            continue
        citados = [c for m in MARKER_RE.finditer(frase) for c in CITE_ID_RE.findall(m.group(1))]
        citados = [c for c in citados if c in textos]
        evidencia = " ".join(textos[c] for c in citados) if citados else todo
        ambito = "cited" if citados else "all_fragments"
        limpia = _plano(_sin_marcadores(frase))
        base = {"sentence": frase[:240], "cited": citados, "scope": ambito}

        p_ev = _p_valores(evidencia)
        p_txt = sorted(_p_valores(limpia))
        for p in p_txt:
            if p not in p_ev:
                hallazgos.append({**base, "kind": "p_value", "value": f"p {p}"})
        if _SIGNIFICACION.search(limpia) and not _SIGNIFICACION.search(evidencia) and not p_ev:
            hallazgos.append({**base, "kind": "significance_claim", "value": None})
        # Los valores p ya se juzgaron aparte: no se repiten como «cifra».
        sin_p = _P_VALOR.sub(" ", limpia)
        n_ev = _numeros(evidencia)
        for n in sorted(_numeros(sin_p)):
            if n not in n_ev:
                hallazgos.append({**base, "kind": "number", "value": n})
    return hallazgos
