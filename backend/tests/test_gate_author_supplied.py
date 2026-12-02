"""SPEC-032 AC17 / T20.16 — V09: clase «aportada por el autor» (ADR-0013). Sin red."""
import asyncio

import pytest

from app.modules.agents.adapters.formateador import AUTHOR_SUPPLIED_LABEL, format_source_deterministic
from app.platform.publication_gate import CriterionStatus
from app.platform.publication_gate.config import GateConfigError, parse_gate
from app.platform.publication_gate.explain import explain
from app.platform.publication_gate.gate import evaluate_gate
from app.platform.publication_gate.reference_resolver import (
    CROSSREF, OPENALEX, ResolverConfig, check_reference_existence,
)
from app.platform.publication_gate.references import check_reference_structure, is_author_supplied

PROPIA = {
    "title": "Informe interno de calibración", "authors": "Pérez, A.", "year": "2024",
    "doi": None, "url": "", "source_class": "author_provided",
    "author_provided_at": "2026-11-24T10:00:00Z", "document_type": "report",
}
IDENT = {"title": "Deep learning", "authors": "LeCun, Y.", "year": "2015", "journal": "Nature",
         "doi": "10.1038/nature14539", "source_class": "identified"}


class Resp:
    def __init__(self, status=404, data=None):
        self.status_code, self._d = status, data

    def json(self):
        return self._d


class Fake:
    def __init__(self):
        self.calls = []

    async def __call__(self, url, *, params=None, headers=None, timeout=10.0):
        self.calls.append(url)
        return Resp(404)


async def _nosleep(_):
    pass


def run(sources, cfg=ResolverConfig()):
    fake = Fake()
    res = asyncio.run(check_reference_existence(sources, cfg, fetch=fake, sleep=_nosleep))
    return res, fake


def test_no_se_consulta_ningun_servicio_por_la_clase():
    (res, _), fake = run([PROPIA])
    assert fake.calls == []
    assert res.evidence[0]["status"] == "author_supplied"


def test_por_defecto_bloquea():
    (res, _), _ = run([PROPIA])
    assert res.blocking and res.status is CriterionStatus.NOT_VERIFIED


def test_warn_no_bloquea_y_se_lista_una_a_una():
    (res, enriched), _ = run([PROPIA, {**PROPIA, "title": "Otro"}], ResolverConfig(author_supplied="warn"))
    assert not res.blocking and res.status is CriterionStatus.PASSED
    assert [e["title"] for e in res.evidence] == ["Informe interno de calibración", "Otro"]
    assert all(e["severity"] == "warn" and e["retraction_checked"] is False for e in res.evidence)


def test_doi_declarado_que_no_resuelve_bloquea_en_ambos_casos():
    mala = {**PROPIA, "doi": "10.9999/inventado"}
    assert not is_author_supplied(mala)
    for sev in ("block", "warn"):
        (res, _), fake = run([mala], ResolverConfig(author_supplied=sev))
        assert res.status is CriterionStatus.FAILED and res.blocking
        assert any(u.startswith(CROSSREF) or u.startswith(OPENALEX) for u in fake.calls)


def test_solo_cuenta_con_declaracion_de_una_persona():
    # Sin el registro de cuándo (que solo escribe la declaración humana) no es la clase.
    assert not is_author_supplied({**PROPIA, "author_provided_at": None})
    assert not is_author_supplied({k: v for k, v in PROPIA.items() if k != "source_class"})


def test_sin_clase_se_comporta_como_antes():
    (res, _), fake = run([IDENT], ResolverConfig(author_supplied="warn"))
    assert fake.calls and res.status is CriterionStatus.FAILED


@pytest.mark.parametrize("campo", ["authors", "year", "title", "document_type"])
def test_estructura_minima_de_la_clase(campo):
    res = check_reference_structure([{**PROPIA, campo: ""}])
    assert res.status is CriterionStatus.FAILED and res.evidence[0]["missing"] == [campo]


def test_estructura_completa_no_exige_identificador_ni_revista():
    assert check_reference_structure([PROPIA]).status is CriterionStatus.PASSED


def test_referencias_etiqueta_la_clase_y_no_las_demas():
    assert AUTHOR_SUPPLIED_LABEL in format_source_deterministic(PROPIA, "apa", 1)
    assert AUTHOR_SUPPLIED_LABEL not in format_source_deterministic(IDENT, "apa", 1)


def test_el_informe_dice_que_no_se_pudo_comprobar_la_retractacion():
    (res, enriched), _ = run([PROPIA], ResolverConfig(author_supplied="warn"))
    resumen = explain([res], enriched, [], {})["reference_existence"]["summary"]
    assert resumen["retraction_unchecked"] == 1
    assert resumen["author_supplied"][0]["severity"] == "warn"


def test_valor_validado_al_cargar_la_plantilla():
    assert parse_gate({"references": {"author_supplied": "warn"}}).references.author_supplied == "warn"
    assert parse_gate({}).references.author_supplied == "block"
    with pytest.raises(GateConfigError, match="author_supplied"):
        parse_gate({"references": {"author_supplied": "ignore"}})


def test_compuerta_completa_con_warn_solo_deja_pasar_la_clase():
    from app.platform.publication_gate.config import GateConfig
    cfg = GateConfig(references=ResolverConfig(author_supplied="warn"))
    texto = "# T\n\n## Introduction\nx\n## Methods\nx\n## Results\nx\n## Discussion\nx\n## References\n1."
    rep = asyncio.run(evaluate_gate(texto, [PROPIA], cfg, fetch=Fake(), sleep=_nosleep))
    ex = next(c for c in rep.criteria if c.criterion == "reference_existence")
    assert not ex.blocking
