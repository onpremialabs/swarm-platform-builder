"""Investigador según el tipo de paper (SPEC-046 / T34.3: AC3, AC9, AC10, AC12).

Reutiliza el mundo y los dobles de `test_investigador_verified_only` (sin red).
"""
import dataclasses
import json

import pytest

from tests.test_investigador_verified_only import (  # noqa: F401
    _doc, _estado, _hit, entorno, mundo,
)
import app.platform.llm as llm_module
from app.modules.agents.adapters import investigador
from app.modules.agents.domain import pipeline_templates
from app.platform import prompt_trim
from app.platform.capabilities import subqueries as subq

PROPUESTA = dict(project_slug="paper-cientifico", paper_type="design_proposal")


async def _biblioteca(proyecto, entorno, n=3):
    for i in range(1, n + 1):
        await _doc(proyecto, i)
    entorno["resultados"]["hits"] = [_hit(i) for i in range(1, n + 1)]


@pytest.mark.asyncio
@pytest.mark.parametrize("tipo,secciones", [
    ("design_proposal", ["problem", "related_work"]),
    ("system_description", ["motivation", "related_work"]),
])
async def test_ac9_las_subpreguntas_son_las_del_tipo_y_ninguna_de_resultados(
    mundo, entorno, tipo, secciones,
):
    await _biblioteca(mundo["p1"], entorno)
    out = await investigador.run_investigador(
        _estado(mundo["p1"], project_slug="paper-cientifico", paper_type=tipo))
    preguntas = out["research_coverage"]["subqueries"]
    assert [q["section"] for q in preguntas] == secciones
    assert all("Aprendizaje por refuerzo" in q["question"] for q in preguntas)
    assert not any("resultado" in q["question"].lower() for q in preguntas)
    assert [c["section"] for c in out["research_coverage"]["coverage"]] == secciones
    consultas = [kw["query"] for kw in entorno["rag"]]
    assert all(q["question"] in consultas for q in preguntas)
    assert not any("resultados y hallazgos" in c for c in consultas)
    assert entorno["llm_subpreguntas"] == []          # el modelo no propone preguntas


@pytest.mark.asyncio
async def test_ac9_al_modelo_solo_se_le_pide_la_traduccion(mundo, entorno, monkeypatch):
    await _biblioteca(mundo["p1"], entorno)
    pedidos = []

    async def llm(prompt, **kw):
        if prompt.startswith("Traduce"):
            pedidos.append(prompt)
            return json.dumps([
                {"id": "q1", "translation": "What problem?", "question": "¿Qué resultados?"},
                {"id": "q9", "translation": "Results?"},
            ])
        return "resumen " + "palabra " * 40

    monkeypatch.setattr(llm_module, "call_llm", llm)
    out = await investigador.run_investigador(_estado(mundo["p1"], **PROPUESTA))
    q1, q2 = out["research_coverage"]["subqueries"]
    assert len(pedidos) == 1 and q1["translation"] == "What problem?" and "translation" not in q2
    assert q1["question"].startswith("¿Qué problema")          # el modelo no cambia la pregunta
    assert "What problem?" in [kw["query"] for kw in entorno["rag"]]


@pytest.mark.asyncio
@pytest.mark.parametrize("tipo", [None, "empirical"])
async def test_ac3_sin_tipo_o_con_el_de_por_defecto_las_subpreguntas_son_las_de_siempre(
    mundo, entorno, tipo,
):
    await _biblioteca(mundo["p1"], entorno)
    out = await investigador.run_investigador(
        _estado(mundo["p1"], project_slug="paper-cientifico", paper_type=tipo))
    assert [q["section"] for q in out["research_coverage"]["subqueries"]] == list(subq.SECCIONES)
    assert "search_offer" not in out["research_coverage"]
    assert len(entorno["llm_subpreguntas"]) == 1


@pytest.mark.asyncio
async def test_ac10_la_seccion_sin_evidencia_se_informa_y_se_ofrece_buscar(
    mundo, entorno, monkeypatch,
):
    p = mundo["p1"]
    await _biblioteca(p, entorno)

    async def solo_problema(**kw):
        # Nada para «trabajo relacionado»: su sub-pregunta no recupera fragmentos.
        return [] if "soluciones existentes" in kw["query"] else list(entorno["resultados"]["hits"])

    monkeypatch.setattr(investigador, "semantic_search_results", solo_problema)
    logs = []
    out = await investigador.run_investigador(_estado(p, logs, **PROPUESTA))
    assert not out.get("abstained") and out["sources"]                # no se pausa
    cobertura = out["research_coverage"]
    assert cobertura["uncovered_sections"] == ["related_work"]
    (oferta,) = cobertura["search_offer"]
    assert oferta["section"] == "related_work"
    assert oferta["label"] == "Trabajo relacionado y brecha"
    assert oferta["queries"] and "soluciones existentes" in oferta["queries"][0]
    assert any("Trabajo relacionado y brecha" in m for _l, m in logs)
    # Ofrecer no es citar: las fuentes son las de la biblioteca que la persona ya aceptó.
    assert {s["doc_id"] for s in out["sources"]} == {"rag-1", "rag-2", "rag-3"}


@pytest.mark.asyncio
async def test_ac10_por_debajo_de_min_sources_la_abstencion_sigue_deteniendo(mundo, entorno):
    await _biblioteca(mundo["p1"], entorno, n=2)
    out = await investigador.run_investigador(_estado(mundo["p1"], **PROPUESTA))
    assert out["abstained"] is True and out["abstention"]["min_sources"] == 3


def _con_minimo(monkeypatch, tipo, minimo):
    paquete = pipeline_templates.package("paper-cientifico")
    tipos = paquete.paper_types
    nuevos = dataclasses.replace(tipos, types=tuple(
        dataclasses.replace(t, min_sources=minimo) if t.id == tipo else t for t in tipos.types))
    copia = dataclasses.replace(paquete, paper_types=nuevos)
    original = pipeline_templates.package
    monkeypatch.setattr(pipeline_templates, "package",
                        lambda slug=None: copia if slug == "paper-cientifico" else original(slug))


@pytest.mark.asyncio
@pytest.mark.parametrize("minimo,fuentes,abstiene", [(2, 2, False), (4, 3, True)])
async def test_ac12_la_abstencion_usa_el_minimo_del_tipo(
    mundo, entorno, monkeypatch, minimo, fuentes, abstiene,
):
    _con_minimo(monkeypatch, "design_proposal", minimo)
    await _biblioteca(mundo["p1"], entorno, n=fuentes)
    out = await investigador.run_investigador(_estado(
        mundo["p1"], **PROPUESTA, agent_settings={"investigador": {"min_sources": 1}}))
    # Solo se mira el mínimo de fuentes: la abstención por contenido es otra regla.
    abstencion = out.get("abstention") or {}
    assert (abstencion.get("reason") == "insufficient_verified_sources") is abstiene
    if abstiene:
        assert abstencion["min_sources"] == minimo


@pytest.mark.asyncio
@pytest.mark.parametrize("tipo", [None, "empirical", "system_description"])
async def test_ac12_sin_declararlo_usa_el_del_proyecto(mundo, entorno, monkeypatch, tipo):
    _con_minimo(monkeypatch, "design_proposal", 1)     # el de otro tipo no se hereda
    await _biblioteca(mundo["p1"], entorno, n=2)
    out = await investigador.run_investigador(
        _estado(mundo["p1"], project_slug="paper-cientifico", paper_type=tipo))
    assert out["abstained"] is True and out["abstention"]["min_sources"] == 3


def test_el_recorte_de_fragmentos_respeta_las_secciones_del_tipo():
    preguntas = [{"id": "q1", "section": "problem"}, {"id": "q2", "section": "related_work"}]
    frags = [{"n": i, "origin": f"[Sub-pregunta {q}: x]"}
             for i, q in enumerate(["q1", "q2", "q2", "q2"])]
    quitados = list(prompt_trim.trim_order(frags, preguntas))
    assert [(s, m) for _f, s, m in quitados] == [
        ("related_work", "section_surplus"), ("related_work", "section_surplus"),
        ("related_work", "section_coverage_lost"), ("problem", "section_coverage_lost"),
    ]
