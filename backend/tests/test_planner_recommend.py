"""SPEC-043 / T31.6 — modelo recomendado por agente (AC11). Sin LLM ni Ollama reales."""
import asyncio
import json
import os

os.environ.setdefault("DEBUG", "true")
os.environ.setdefault("SECRET_KEY", "ci-secret-not-for-prod")

import pytest  # noqa: E402

from app.platform.planner import (  # noqa: E402
    InstalledModel, build_catalog, pairs_from_loops, propose as propose_mod, propose_plan,
    recommend_models,
)
from app.platform.planner.recommend import (  # noqa: E402
    DISTINCT_UNMET, NO_CANDIDATE, NO_MODEL, RECOMMENDED, ProfileRule,
)
from app.platform.projects import loader  # noqa: E402

PERFILES = {"investigador": {"model_profile": "light"}, "redactor": {"model_profile": "writing"},
            "revisor": {"model_profile": "reasoning"}, "formateador": {"model_profile": "light"}}
PAQUETE = loader.load("alejandria-magazine")
PARES = pairs_from_loops(PAQUETE.graph.loops)
PLAN = ["investigador", "redactor", "revisor", "formateador", "publicador"]
# Caso de prueba del 2026-11-26: un 7B instruct y un 9B de prosa.
INSTALADOS = [InstalledModel("qwen2.5:7b-instruct", 7.6, "fits_gpu"),
              InstalledModel("qwen3.5:9b", 9.0, "fits_gpu")]


@pytest.fixture(scope="module")
def catalogo():
    return build_catalog(PAQUETE, PERFILES)


def por_agente(recs):
    return {r.agent: r for r in recs}


def test_cada_agente_con_perfil_lleva_modelo_y_revisor_distinto(catalogo):
    r = por_agente(recommend_models(PLAN, catalogo, INSTALADOS, review_pairs=PARES))
    assert r["redactor"].model == "qwen3.5:9b" and r["redactor"].status == RECOMMENDED
    assert r["revisor"].model == "qwen2.5:7b-instruct"
    assert r["revisor"].model != r["redactor"].model
    assert r["investigador"].model == "qwen2.5:7b-instruct"  # light: el más pequeño
    assert r["publicador"].status == NO_MODEL and r["publicador"].model is None


def test_revisor_distinto_aunque_el_orden_de_inventario_cambie(catalogo):
    r = por_agente(recommend_models(PLAN, catalogo, list(reversed(INSTALADOS)), review_pairs=PARES))
    assert r["revisor"].model != r["redactor"].model


def test_un_solo_modelo_el_revisor_no_recibe_el_del_redactor(catalogo):
    r = por_agente(recommend_models(PLAN, catalogo, [INSTALADOS[1]], review_pairs=PARES))
    assert r["redactor"].model == "qwen3.5:9b"
    assert r["revisor"].status == DISTINCT_UNMET and r["revisor"].model is None
    assert "distinto" in r["revisor"].reason


def test_sin_candidato_se_dice_en_vez_de_elegir_uno_que_no_cumple(catalogo):
    no_caben = [InstalledModel("grande:70b", 70, "does_not_fit"), InstalledModel("cpu:7b", 7, "fits_cpu")]
    r = por_agente(recommend_models(PLAN, catalogo, no_caben, review_pairs=PARES))
    for a in ("investigador", "redactor", "revisor", "formateador"):
        assert r[a].status == NO_CANDIDATE and r[a].model is None and r[a].reason
    sin_nada = recommend_models(PLAN, catalogo, [], review_pairs=PARES)
    assert all(x.model is None for x in sin_nada)


def test_minimo_de_parametros_del_perfil(catalogo):
    reglas = {"writing": ProfileRule("largest", min_params_b=8)}
    r = por_agente(recommend_models(PLAN, catalogo, [INSTALADOS[0]], review_pairs=PARES, rules=reglas))
    assert r["redactor"].status == NO_CANDIDATE


def test_fits_partial_solo_si_nada_mas_cabe_y_avisa(catalogo):
    inst = [InstalledModel("a:7b", 7, "fits_gpu"), InstalledModel("b:30b", 30, "fits_partial")]
    assert por_agente(recommend_models(["redactor"], catalogo, inst))["redactor"].model == "a:7b"
    r = por_agente(recommend_models(["redactor"], catalogo, [inst[1]]))["redactor"]
    assert r.model == "b:30b" and r.warning


def test_no_hay_tabla_de_agentes_en_el_modulo():
    import app.platform.planner.recommend as mod
    src = open(mod.__file__, encoding="utf-8").read()
    for nombre in ("redactor", "revisor", "investigador", "formateador", "publicador", "qwen"):
        assert f'"{nombre}' not in src and f"'{nombre}" not in src


def test_propose_plan_incluye_recomendaciones(catalogo, monkeypatch):
    async def fake(prompt, **kw):
        return json.dumps({"agents": [{"name": n, "reason": "x"} for n in PLAN]})
    monkeypatch.setattr(propose_mod, "call_llm", fake)
    art = {"title": "T", "focus": "F", "keywords": ["k"]}
    p = asyncio.run(propose_plan(catalogo, art, installed_models=INSTALADOS, review_pairs=PARES))
    assert {r.agent for r in p.recommendations} == set(PLAN)
    assert len(p.as_dict()["model_recommendations"]) == len(PLAN)
    sin = asyncio.run(propose_plan(catalogo, art))
    assert sin.recommendations == ()
