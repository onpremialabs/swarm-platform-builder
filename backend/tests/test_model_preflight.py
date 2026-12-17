"""#732 — antes de ejecutar el pipeline se comprueban los modelos Ollama.

Sin Ollama en marcha: el inventario se sustituye en cada test.
"""
import pytest

from test_project_isolation import (  # noqa: F401  (fixtures de ese módulo)
    _cabeceras, _token, client, db,
)
from test_run_flow_rules import _articulo, _run

from app.core.config import settings
from app.modules.agents.domain import pipeline_templates
from app.platform import model_preflight

AGENTES = ["investigador", "redactor", "revisor", "formateador", "publicador"]
PIPELINE = {"gemma2:2b", "llama3.2:3b", "llama3.2:1b"}
JUEZ = "qwen2.5:7b-instruct"


async def _check(ajustes, **kw):
    paquete = pipeline_templates.package("paper-cientifico")
    return await model_preflight.check_models(AGENTES, ajustes, agents=paquete.agents, **kw)


def _inventario(monkeypatch, modelos):
    async def _fake():
        return None if modelos is None else {model_preflight._canonical(m) for m in modelos}

    monkeypatch.setattr(settings, "LLM_PROVIDER", "ollama")
    monkeypatch.setattr(model_preflight, "installed_ollama_models", _fake)


@pytest.mark.asyncio
async def test_dice_que_modelos_faltan_y_quien_los_pide(monkeypatch):
    _inventario(monkeypatch, {"gemma2:2b"})
    previo = await _check({}, judge=True)
    assert previo.missing == {
        "llama3.2:3b": ["redactor", "formateador"],
        "llama3.2:1b": ["revisor"],
    }
    assert "ollama pull llama3.2:3b" in previo.message
    assert JUEZ in previo.warnings[0]


@pytest.mark.asyncio
async def test_el_ajuste_de_la_ejecucion_es_el_que_se_comprueba(monkeypatch):
    _inventario(monkeypatch, {"mistral:latest"})
    ajustes = {a: {"model": "Mistral"} for a in AGENTES}
    previo = await _check(ajustes)
    assert previo.missing == {} and previo.warnings == []


@pytest.mark.asyncio
async def test_otro_proveedor_no_consulta_ollama(monkeypatch):
    _inventario(monkeypatch, set())
    monkeypatch.setattr(settings, "LLM_PROVIDER", "anthropic")
    previo = await _check({}, judge=True)
    assert previo.missing == {} and previo.warnings == []


@pytest.mark.asyncio
async def test_ollama_sin_respuesta_avisa_y_no_bloquea(monkeypatch):
    _inventario(monkeypatch, None)
    previo = await _check({})
    assert previo.missing == {} and previo.warnings


@pytest.mark.asyncio
async def test_run_rechaza_si_falta_un_modelo_y_no_lanza(db, client, monkeypatch):
    _inventario(monkeypatch, {"gemma2:2b"})
    autora, proyecto, art = await _articulo("m1@ejemplo.com", "")
    resp, lanzados = await _run(client, autora, proyecto, art, ["redactor", "revisor"], monkeypatch)
    assert resp.status_code == 409, resp.text
    detalle = resp.json()["detail"]
    assert detalle["code"] == "missing_models"
    assert {m["model"] for m in detalle["missing_models"]} == {"llama3.2:3b", "llama3.2:1b"}
    assert lanzados == []


@pytest.mark.asyncio
async def test_run_sin_el_juez_se_lanza_con_aviso(db, client, monkeypatch):
    _inventario(monkeypatch, PIPELINE)
    autora, proyecto, art = await _articulo("m2@ejemplo.com", "")
    # El proyecto de prueba cae en la plantilla Publicaciones; se fuerza la del paper,
    # que es la que declara el juez.
    import app.routers.agents as agents_router

    async def _paper(session, project_id):
        return "paper-cientifico"

    monkeypatch.setattr(agents_router, "slug_for_project", _paper)
    # Con la plantilla del paper el lanzamiento exige la ficha del estudio (SPEC-033/T21.3).
    from app.core.database import AsyncSessionLocal
    from app.models import ArticleModel
    async with AsyncSessionLocal() as s:
        (await s.get(ArticleModel, art)).study_brief = {
            "question": "¿Q?", "study_type": "rct", "reporting_guide": "consort"}
        await s.commit()
    resp, lanzados = await _run(
        client, autora, proyecto, art, ["redactor", "revisor", "publicador"], monkeypatch)
    assert resp.status_code == 200, resp.text
    assert JUEZ in resp.json()["warnings"][0]
    assert len(lanzados) == 1


def test_el_readme_lista_todos_los_modelos_de_los_perfiles():
    from pathlib import Path

    import yaml

    raiz = Path(__file__).resolve().parents[2]
    readme = (raiz / "README.md").read_text(encoding="utf-8")
    for perfil in (raiz / "backend" / "projects").glob("*/agents/*.agent.md"):
        cabecera = yaml.safe_load(perfil.read_text(encoding="utf-8").split("---", 2)[1])
        modelo = (cabecera.get("models") or {}).get("ollama")
        if modelo:
            assert f"ollama pull {modelo}" in readme, f"{perfil.name}: {modelo}"
