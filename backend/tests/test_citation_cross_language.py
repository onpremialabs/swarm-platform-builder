"""#774 — soporte de citas cuando el manuscrito y la fuente están en idiomas distintos.

El solape léxico entre una afirmación en español y un extracto en inglés es casi nulo
aunque sea una traducción fiel: la cita quedaba `low_overlap` y el juez no la veía.
"""
import pytest

from app.platform.publication_gate import CriterionStatus
from app.platform.publication_gate.citation_judge import judge_links
from app.platform.publication_gate.citation_support import (
    check_citation_support, cross_language, overlap,
)

AFIRMACION = ("El lenguaje Python se ha consolidado como una opción atractiva para el desarrollo "
              "de algoritmos y el análisis exploratorio de datos.")
EXTRACTO = ("The Python programming language is establishing itself as one of the most popular "
            "languages for scientific computing. It is an appealing choice for algorithmic work.")
TEXTO = "Texto del manuscrito [F1]."


def _link(**kw):
    base = {"citation_key": "F1", "claim_index": 0, "claim": AFIRMACION, "doc_id": "d1",
            "excerpt": EXTRACTO, "status": "not_verified", "rationale": None, "confirmed_at": None}
    base.update(kw)
    return base


def _juez(veredicto):
    async def call(prompt, **kw):
        return '{"verdict": "%s", "rationale": "motivo"}' % veredicto
    return call


def test_detecta_idiomas_distintos_en_ambos_sentidos():
    assert overlap(AFIRMACION, EXTRACTO) < 0.25
    assert cross_language(AFIRMACION, EXTRACTO)
    assert cross_language(EXTRACTO, AFIRMACION)


@pytest.mark.parametrize("claim,excerpt", [
    (AFIRMACION, AFIRMACION),              # mismo idioma
    (EXTRACTO, EXTRACTO),
    ("Pedregosa et al.", EXTRACTO),        # sin señal suficiente
    (AFIRMACION, "NumPy SciPy 2020"),
    ("", EXTRACTO),
])
def test_ante_la_duda_no_se_considera_otro_idioma(claim, excerpt):
    assert not cross_language(claim, excerpt)


@pytest.mark.asyncio
@pytest.mark.parametrize("veredicto,estado", [
    ("supported", CriterionStatus.PASSED),
    ("unsupported", CriterionStatus.FAILED),
    ("partial", CriterionStatus.NOT_VERIFIED),
])
async def test_entre_idiomas_decide_el_juez(veredicto, estado):
    link = _link()
    assert await judge_links([link], 0.25, call=_juez(veredicto)) == 1
    assert check_citation_support(TEXTO, [link], 0.25, judge_required=True).status == estado


def test_sin_veredicto_no_se_aprueba():
    r = check_citation_support(TEXTO, [_link()], 0.25, judge_required=True)
    assert r.status == CriterionStatus.NOT_VERIFIED
    assert r.evidence[0]["reason"] == "judge_unavailable"


def test_sin_juez_declarado_va_a_revision_humana():
    r = check_citation_support(TEXTO, [_link()], 0.25)
    assert r.status == CriterionStatus.NOT_VERIFIED
    assert r.evidence[0] == {"citation_key": "F1", "claim_index": 0,
                             "reason": "cross_language", "needs_human_review": True}


@pytest.mark.asyncio
async def test_en_el_mismo_idioma_el_solape_bajo_sigue_sin_llegar_al_juez():
    link = _link(claim="La luna es de queso y los gatos vuelan por las noches sin permiso.",
                 excerpt="La dosis diaria de metformina redujo la glucosa en los adultos.")
    assert await judge_links([link], 0.25, call=_juez("supported")) == 0
    r = check_citation_support(TEXTO, [link], 0.25, judge_required=True)
    assert r.evidence[0]["reason"] == "low_overlap"
