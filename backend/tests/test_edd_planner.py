"""Datasets EDD del planificador (SPEC-043 / T31.8 / AC13)."""
import os

os.environ.setdefault("DEBUG", "true")
os.environ.setdefault("SECRET_KEY", "ci-secret-not-for-prod")

import pytest  # noqa: E402

from evals.agent_behavior import loader, providers, runner  # noqa: E402


@pytest.mark.parametrize("dataset", ["planificador-golden", "planificador-regressions"])
def test_los_datasets_declaran_su_provenance(dataset):
    ds = loader.load_by_id(dataset)
    assert ds.provenance == "handwritten"
    assert ds.agents() == ("planificador",)


@pytest.mark.asyncio
async def test_el_golden_pasa_entero_y_es_linea_base_del_gate():
    informe = await runner.run("planificador-golden", mode="replay")
    assert informe.passed, [(c.case_id, [m.detail for m in c.metrics if not m.passed]) for c in informe.cases]
    assert informe.scores() == {"plan_minimality": 100.0, "plan_validity": 100.0}
    assert informe.context.dataset_provenance == "handwritten"


ESPERADO = {
    "omite-el-publicador": "must_end_with_closing_agent",
    "agente-inexistente": "unknown_agent",
    "sin-redactor-sin-cuerpo-previo": "missing_writer",
}


@pytest.mark.asyncio
async def test_las_regresiones_fallan_a_proposito_por_la_regla_esperada():
    informe = await runner.run("planificador-regressions", mode="replay")
    assert not informe.passed
    por_caso = {c.case_id: c for c in informe.cases}
    assert all(not c.passed for c in informe.cases)
    for caso, codigo in ESPERADO.items():
        validez = next(m for m in por_caso[caso].metrics if m.name == "plan_validity")
        assert not validez.passed and codigo in validez.detail
    # El plan inflado es ejecutable: solo la minimalidad lo caza.
    inflado = {m.name: m for m in por_caso["plan-inflado-con-cuerpo-previo"].metrics}
    assert inflado["plan_validity"].passed and not inflado["plan_minimality"].passed


@pytest.mark.asyncio
async def test_salida_que_no_es_un_plan_falla_y_no_se_salta():
    caso = loader.load_by_id("planificador-golden").cases[0]
    from dataclasses import replace
    roto = replace(caso, recorded_output="no es json")
    res = await runner.evaluate_case(roto, providers.ReplayProvider())
    assert not res.passed
    assert {m.name for m in res.metrics if m.skipped_reason is None} == {"plan_validity", "plan_minimality"}


@pytest.mark.asyncio
async def test_live_usa_el_planificador_real_y_falla_cerrado(monkeypatch):
    from app.platform.planner import propose

    async def sin_plan(*_a, **_k):
        raise propose.PlanProposalError("el LLM no respondió", (), 1)

    monkeypatch.setattr(propose, "propose_plan", sin_plan)
    assert isinstance(providers.build("live", "planificador"), providers.PlannerProvider)
    caso = loader.load_by_id("planificador-golden").cases[0]
    res = await runner.evaluate_case(caso, providers.build("live", "planificador"))
    assert not res.passed
    assert "el LLM no respondió" in next(m for m in res.metrics if m.name == "plan_validity").detail
