"""T33.3 (#794): el revisor toma umbral y vueltas de su perfil, también si está en BD (SPEC-045/AC4).

Se compila el grafo con el orquestador; solo se simulan el LLM, la biblioteca y la envoltura de nodo.
"""
import asyncio
import os
import uuid

os.environ.setdefault("DEBUG", "true")
os.environ.setdefault("SECRET_KEY", "ci-secret-not-for-prod")

import pytest  # noqa: E402
from fastapi import HTTPException  # noqa: E402

from app.models import AgentProfileModel  # noqa: E402
from app.modules.agents.adapters import generic  # noqa: E402
from app.modules.agents.application import use_cases  # noqa: E402
from app.routers.agents import _check_agent_kind  # noqa: E402

FLUJO = ["autor-bd", "juez-bd", "cierre-bd"]


def _perfil(slug, **campos):
    """El perfil tal y como sale de una fila de `agent_profiles`."""
    base = {"slug": slug, "name": slug, "content": "", "temperature": 0.2, "rag_enabled": False,
            "graph_rag_enabled": False, "semantic_search_enabled": False, "rag_collection": "rag_docs",
            "rag_doc_ids": [], "prompt_template": f"AGENTE {slug}", "archetype": ""}
    return generic.profile_from_db(AgentProfileModel(**{**base, **campos}))


def _agentes(**juez):
    return {
        "autor-bd": _perfil("autor-bd", archetype="redactor"),
        "juez-bd": _perfil("juez-bd", archetype="revisor", **juez),
        "cierre-bd": _perfil("cierre-bd"),
    }


def _nota(score):
    return f'{{"approval_score": {score}, "feedback": ["motivo {score}"]}}'


def _ejecutar(monkeypatch, agentes, notas, flujo=FLUJO):
    llamadas = []
    notas = list(notas)

    async def llm(prompt, **_):
        agente = prompt.split()[1]
        llamadas.append(agente)
        if agente != "juez-bd":
            return f"salida de {agente}"
        return notas.pop(0) if len(notas) > 1 else notas[0]

    def envoltura(_nombre, runner):
        async def nodo(state):
            return await runner(state)
        return nodo

    monkeypatch.setattr(generic, "call_llm", llm)
    monkeypatch.setattr(use_cases, "make_node_wrapper", envoltura)
    grafo = use_cases.Orchestrator.compile_graph(flujo, None, agentes)
    estado = {"title": "Un título", "keywords": [], "agent_settings": {}, "agent_output": "",
              "research_data": "", "draft_text": "", "feedback": [], "approval_score": 100.0,
              "loop_count": 0, "flow_sequence": flujo}
    final = asyncio.run(grafo.ainvoke(estado, {"configurable": {"thread_id": str(uuid.uuid4())}}))
    return llamadas, final


def test_un_revisor_de_bd_rechaza_y_el_flujo_vuelve_al_redactor(monkeypatch):
    llamadas, final = _ejecutar(monkeypatch, _agentes(), [_nota(40), _nota(90)])
    assert llamadas == ["autor-bd", "juez-bd", "autor-bd", "juez-bd", "cierre-bd"]
    assert final["approval_score"] == 90 and final["feedback"] == ["motivo 40", "motivo 90"]


@pytest.mark.parametrize("umbral,pasa", [(None, False), (70, True), (95, False)])
def test_el_umbral_es_el_del_perfil(monkeypatch, umbral, pasa):
    llamadas, _ = _ejecutar(monkeypatch, _agentes(review_threshold=umbral), [_nota(75)])
    assert ("cierre-bd" in llamadas) is pasa


@pytest.mark.parametrize("vueltas,revisiones", [(None, 3), (1, 1), (2, 2)])
def test_las_vueltas_son_las_del_perfil_y_agotadas_se_detiene(monkeypatch, vueltas, revisiones):
    agentes = _agentes(review_max_loops=vueltas)
    llamadas, final = _ejecutar(monkeypatch, agentes, [_nota(10)])
    assert llamadas.count("juez-bd") == revisiones
    assert "cierre-bd" not in llamadas
    bucle = use_cases._loops_for_flow(FLUJO, None, agentes)[-1]
    assert use_cases.review_exhausted(bucle, final)


def test_vuelve_al_redactor_aunque_haya_otro_agente_en_medio(monkeypatch):
    agentes = {**_agentes(), "nota-bd": _perfil("nota-bd")}
    flujo = ["autor-bd", "nota-bd", "juez-bd"]
    llamadas, _ = _ejecutar(monkeypatch, agentes, [_nota(10), _nota(90)], flujo)
    assert llamadas == ["autor-bd", "nota-bd", "juez-bd", "autor-bd", "nota-bd", "juez-bd"]


def test_el_resultado_del_flujo_no_es_el_del_revisor_de_bd():
    estado = {"agent_output": "el documento"}
    assert use_cases._generic_result(estado, ["autor-bd", "juez-bd"], _agentes()) == "el documento"


@pytest.mark.parametrize("respuesta", ["muy bien", '{"approval_score": 101}', '{"approval_score": -1}'])
def test_sin_puntuacion_valida_la_ejecucion_se_detiene(monkeypatch, respuesta):
    with pytest.raises(RuntimeError, match="puntuación válida"):
        _ejecutar(monkeypatch, _agentes(), [respuesta])


@pytest.mark.parametrize("campos", [
    {"review_threshold": 0}, {"review_threshold": 59}, {"review_threshold": 96},
    {"review_max_loops": 0}, {"review_max_loops": 4},
])
def test_fuera_de_los_limites_del_catalogo_no_se_ejecuta(monkeypatch, campos):
    with pytest.raises(ValueError, match="debe ser un entero entre"):
        _ejecutar(monkeypatch, _agentes(**campos), [_nota(90)])


def test_un_agent_md_tambien_declara_sus_limites(tmp_path, monkeypatch):
    ruta = tmp_path / "juez.agent.md"
    ruta.write_text("---\narchetype: revisor\nreview_threshold: 65\nreview_max_loops: 2\n---\n", encoding="utf-8")
    monkeypatch.setattr(generic, "find_profile", {"juez": ruta}.get)
    bucle = use_cases._loops_for_flow(["autor", "juez"], None)[-1]
    assert (bucle.reviewer, bucle.threshold, bucle.max_loops) == ("juez", 65, 2)


@pytest.mark.parametrize("kind", [
    {"archetype": "inventado"}, {"archetype": "revisor", "review_threshold": 10},
    {"archetype": "revisor", "review_max_loops": "3"},
])
def test_la_api_rechaza_lo_que_no_esta_en_el_catalogo(kind):
    with pytest.raises(HTTPException) as error:
        _check_agent_kind(kind)
    assert error.value.status_code == 422


def test_la_api_acepta_un_revisor_dentro_de_los_limites():
    _check_agent_kind({"archetype": "revisor", "review_threshold": 85, "review_max_loops": 2})
    _check_agent_kind({"archetype": ""})
