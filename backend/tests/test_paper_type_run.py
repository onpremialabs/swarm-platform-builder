"""Tipo de paper y componentes en la ejecución (SPEC-046 / T34.2: AC2, AC3, AC8, AC13, AC22)."""
import uuid
from datetime import datetime

import pytest
from sqlalchemy import create_engine, select, text

from alembic import command

from test_migrations import _async_url, _config, _sync_url
from test_planner_launch import _nuevo_cliente, _plan, _plan_actual, lanzados, rag  # noqa: F401
from test_project_isolation import (  # noqa: F401  (fixtures y ayudas de ese módulo)
    _cabeceras, _proyecto, _token, _usuario, db,
)
from app.core.database import AsyncSessionLocal
from app.models import (
    AgentRunModel, AgentRunStepModel, ArticleModel, ArticleStatus, ProjectModel,
    ProjectUseCaseType, UserRole,
)
from app.modules.agents.adapters import redactor as adapter_redactor
from app.modules.agents.application import use_cases as orquestador
from app.modules.agents.domain import pipeline_templates
from app.platform.publication_gate.service import evaluate_and_store, is_current

FLUJO = ["investigador", "redactor", "revisor", "formateador", "publicador"]
COMPONENTES = [{"name": "Motor", "status": "implemented"}, {"name": "Sandbox", "status": "planned"}]


#: Ficha mínima válida del catálogo de Paper científico (SPEC-033/T21.3: sin ella no se lanza).
BRIEF = {"question": "¿Mejora X a Y?", "study_type": "rct", "reporting_guide": "consort"}


async def _entorno(tipo_proyecto=ProjectUseCaseType.PAPER_CIENTIFICO, **campos):
    if tipo_proyecto == ProjectUseCaseType.PAPER_CIENTIFICO:
        campos.setdefault("study_brief", BRIEF)
    autora = await _usuario("autora@ejemplo.com", UserRole.REDACTOR)
    proyecto = await _proyecto("P", owner_id=autora.id)
    async with AsyncSessionLocal() as s:
        (await s.get(ProjectModel, proyecto.id)).use_case_type = tipo_proyecto
        art = ArticleModel(title="Titulo", author_id=autora.id, project_id=proyecto.id, **campos)
        s.add(art)
        await s.commit()
        await s.refresh(art)
    return autora, proyecto, art


async def _run(autora, proyecto, art, resume=False, **body):
    body.setdefault("flow_sequence", FLUJO)
    # Un tipo distinto del por defecto exige descripción (AC20, T34.3).
    if body.get("paper_type") in ("design_proposal", "system_description"):
        body.setdefault("context_description", "Lo que se propone")
    async with _nuevo_cliente() as ac:
        token = await _token(ac, autora.email)
        return await ac.post(
            f"/api/v1/agents/{art.id}/run", json=body,
            params={"resume": "true"} if resume else {},
            headers=_cabeceras(token, proyecto.id),
        )


async def _leer(art) -> ArticleModel:
    async with AsyncSessionLocal() as s:
        return await s.get(ArticleModel, art.id)


def _aprobado(**extra):
    """Campos de un artículo redactado, aprobado y publicado."""
    cuando = datetime(2026, 12, 1)
    return dict(body="Texto redactado", status=ArticleStatus.PUBLISHED, approved_by=uuid.uuid4(),
                approved_at=cuando, published_at=cuando, approved_text_sha256="a" * 64,
                self_approved=True, **extra)


# ── AC2: se guarda, viaja y se conserva ─────────────────────────────────────

@pytest.mark.asyncio
async def test_el_tipo_elegido_se_guarda_y_viaja_al_pipeline(db, lanzados):
    autora, proy, art = await _entorno()
    r = await _run(autora, proy, art, paper_type="system_description",
                   components=[{"name": " Motor ", "status": "implemented"}, {"name": "Sandbox"}],
                   context_description="Un sistema de agentes")
    assert r.status_code == 200, r.text
    k = lanzados[0]
    assert k["paper_type"] == "system_description" and k["components"] == COMPONENTES
    assert k["context_description"] == "Un sistema de agentes"
    a = await _leer(art)
    assert a.paper_type == "system_description" and a.components == COMPONENTES
    assert a.run_description == "Un sistema de agentes"


@pytest.mark.asyncio
@pytest.mark.parametrize("resume", [False, True])
async def test_reejecutar_o_reanudar_sin_decir_tipo_usa_el_mismo(db, lanzados, resume):
    autora, proy, art = await _entorno(
        paper_type="system_description", components=COMPONENTES, run_description="Guardada")
    r = await _run(autora, proy, art, resume=resume)
    assert r.status_code == 200, r.text
    k = lanzados[0]
    assert (k["paper_type"], k["components"], k["context_description"]) == (
        "system_description", COMPONENTES, "Guardada")
    assert k["agent_settings"]["investigador"]["context_hint"] == "Guardada"


@pytest.mark.asyncio
async def test_una_reanudacion_no_cambia_de_tipo(db, lanzados):
    autora, proy, art = await _entorno(paper_type="design_proposal", run_description="Guardada")
    r = await _run(autora, proy, art, resume=True, paper_type="empirical")
    assert r.status_code == 409, r.text
    assert r.json()["detail"]["code"] == "paper_type_changed_on_resume"
    assert lanzados == [] and (await _leer(art)).paper_type == "design_proposal"


@pytest.mark.asyncio
async def test_el_plan_elige_tipo_en_el_lanzamiento(db, rag, lanzados):
    autora, proy, art = await _entorno()
    plan = await _plan(art, proy, FLUJO)
    r = await _run(autora, proy, art, flow_sequence=[], plan_id=str(plan.id),
                   paper_type="design_proposal")
    assert r.status_code == 200, r.text
    assert lanzados[0]["paper_type"] == "design_proposal"
    assert (await _leer(art)).paper_type == "design_proposal"


@pytest.mark.asyncio
async def test_el_tipo_queda_en_la_traza_y_la_reanudacion_del_checkpoint_lo_conserva(db, monkeypatch):
    autora, proy, art = await _entorno()
    vistos = []

    async def redactor(state):
        vistos.append((state["paper_type"], state["components"]))
        if len(vistos) == 1:
            raise RuntimeError("fallo")
        return {"draft_text": "borrador"}

    monkeypatch.setattr(adapter_redactor, "run_redactor", redactor)
    base = dict(article_id=art.id, author_id=autora.id, title="T", keywords=[],
                scientific_format="apa", flow_sequence=["redactor"])
    with pytest.raises(RuntimeError):
        await orquestador.Orchestrator.run(
            **base, paper_type="design_proposal", components=COMPONENTES)
    await orquestador.Orchestrator.run(**base, resume=True)

    assert vistos == [("design_proposal", COMPONENTES)] * 2
    async with AsyncSessionLocal() as s:
        runs = (await s.execute(select(AgentRunModel))).scalars().all()
        pasos = (await s.execute(select(AgentRunStepModel))).scalars().all()
    assert [r.input_payload["paper_type"] for r in runs] == ["design_proposal"] * 2
    assert [p.params["paper_type"] for p in pasos] == ["design_proposal"] * 2


# ── AC3: sin tipo, lo de siempre ────────────────────────────────────────────

@pytest.mark.asyncio
async def test_sin_tipo_se_usa_el_de_por_defecto_sin_cambiar_nada(db, lanzados):
    autora, proy, art = await _entorno(**_aprobado())
    r = await _run(autora, proy, art, flow_sequence=["formateador", "publicador"])
    assert r.status_code == 200, r.text
    k = lanzados[0]
    assert (k["paper_type"], k["components"], k["context_description"]) == ("empirical", [], "")
    a = await _leer(art)
    assert a.paper_type is None and a.components is None
    assert a.status == ArticleStatus.PUBLISHED and a.approved_by is not None


@pytest.mark.asyncio
async def test_elegir_el_tipo_por_defecto_no_recupera_la_descripcion_ni_cambia_de_tipo(db, lanzados):
    autora, proy, art = await _entorno(run_description="Antigua", **_aprobado())
    r = await _run(autora, proy, art, paper_type="empirical", flow_sequence=["formateador"])
    assert r.status_code == 200, r.text
    assert lanzados[0]["context_description"] == ""
    a = await _leer(art)
    assert a.paper_type is None and a.approved_by is not None and a.run_description == "Antigua"


@pytest.mark.asyncio
async def test_proyecto_sin_tipos(db, lanzados):
    autora, proy, art = await _entorno(ProjectUseCaseType.PUBLICACIONES)
    r = await _run(autora, proy, art, paper_type="empirical")
    assert r.status_code == 422 and lanzados == [], r.text
    r = await _run(autora, proy, art)
    assert r.status_code == 200, r.text
    assert lanzados[0]["paper_type"] is None and (await _leer(art)).paper_type is None


def test_la_migracion_deja_los_articulos_previos_sin_tipo_y_es_reversible(tmp_path):
    ruta = tmp_path / "previa.db"
    config = _config(_async_url(ruta))
    command.upgrade(config, "0022_rename_publicaciones")
    motor = create_engine(_sync_url(ruta))
    try:
        with motor.begin() as conn:
            conn.execute(text(
                "INSERT INTO articles (id, title, body, status, authors, abstract, paper_html, theme, "
                "author_id, created_at, updated_at) VALUES ('a', 't', '', 'DRAFT', '[]', '', '', '{}', "
                "'u', '2026-01-01', '2026-01-01')"))
        command.upgrade(config, "head")
        with motor.connect() as conn:
            assert conn.execute(text(
                "SELECT paper_type, run_description, components FROM articles"
            )).one() == (None, None, None)
        command.downgrade(config, "0022_rename_publicaciones")
        with motor.connect() as conn:
            columnas = [f[1] for f in conn.execute(text("PRAGMA table_info(articles)"))]
        assert "paper_type" not in columnas and "components" not in columnas
    finally:
        motor.dispose()


# ── AC8: sin lista de componentes no corre nada ─────────────────────────────

@pytest.mark.asyncio
@pytest.mark.parametrize("extra", [{}, {"components": []}])
async def test_la_descripcion_de_sistema_exige_componentes(db, lanzados, extra):
    autora, proy, art = await _entorno()
    r = await _run(autora, proy, art, paper_type="system_description", **extra)
    assert r.status_code == 422, r.text
    assert r.json()["detail"]["code"] == "components_required"
    assert lanzados == [] and (await _leer(art)).paper_type is None


@pytest.mark.asyncio
async def test_la_propuesta_no_exige_componentes(db, lanzados):
    autora, proy, art = await _entorno()
    r = await _run(autora, proy, art, paper_type="design_proposal")
    assert r.status_code == 200, r.text
    tipos = pipeline_templates.package("paper-cientifico").paper_types
    assert [t.id for t in tipos.types if t.requires_components] == ["system_description"]


# ── AC13: cambiar de tipo ───────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_editar_el_articulo_no_cambia_su_tipo(db):
    autora, proy, art = await _entorno(body="Texto", paper_type="design_proposal")
    async with _nuevo_cliente() as ac:
        token = await _token(ac, autora.email)
        r = await ac.put(f"/api/v1/articles/{art.id}", headers=_cabeceras(token, proy.id),
                         json={"title": "Otro", "paper_type": "empirical", "components": []})
    assert r.status_code == 200, r.text
    assert r.json()["paper_type"] == "design_proposal"
    assert (await _leer(art)).paper_type == "design_proposal"


@pytest.mark.asyncio
async def test_reejecutar_con_otro_tipo_anula_la_aprobacion(db, lanzados):
    autora, proy, art = await _entorno(**_aprobado())
    r = await _run(autora, proy, art, paper_type="design_proposal")
    assert r.status_code == 200, r.text
    a = await _leer(art)
    assert a.paper_type == "design_proposal" and a.status == ArticleStatus.DRAFT
    assert (a.approved_by, a.approved_at, a.approved_text_sha256, a.published_at) == (None,) * 4
    assert a.self_approved is False


@pytest.mark.asyncio
async def test_reejecutar_con_el_mismo_tipo_no_la_toca(db, lanzados):
    autora, proy, art = await _entorno(paper_type="design_proposal", **_aprobado())
    assert (await _run(autora, proy, art, paper_type="design_proposal")).status_code == 200
    a = await _leer(art)
    assert a.status == ArticleStatus.PUBLISHED and a.approved_by is not None


@pytest.mark.asyncio
async def test_sin_redactor_no_se_cambia_el_tipo_de_un_texto_redactado(db, lanzados):
    autora, proy, art = await _entorno(**_aprobado())
    r = await _run(autora, proy, art, paper_type="design_proposal",
                   flow_sequence=["revisor", "formateador", "publicador"])
    assert r.status_code == 409, r.text
    assert r.json()["detail"]["code"] == "paper_type_needs_writer"
    a = await _leer(art)
    assert lanzados == [] and a.paper_type is None and a.approved_by is not None


@pytest.mark.asyncio
async def test_un_plan_sin_redactor_tampoco_cambia_el_tipo(db, rag, lanzados):
    autora, proy, art = await _entorno(body="Texto redactado")
    plan = await _plan(art, proy, ["revisor", "formateador", "publicador"])
    r = await _run(autora, proy, art, flow_sequence=[], plan_id=str(plan.id),
                   paper_type="design_proposal")
    assert r.status_code == 409, r.text
    assert "paper_type_needs_writer" in {m["rule"] for m in r.json()["detail"]["reasons"]}
    assert lanzados == [] and (await _plan_actual(plan.id)).launches[-1]["outcome"] == "denied"


@pytest.mark.asyncio
async def test_el_informe_de_la_compuerta_de_otro_tipo_no_esta_vigente(db):
    """Sin esto, un fallo de la reejecución dejaría aprobable el informe del tipo anterior."""
    _, _, art = await _entorno(body="Texto redactado")
    compuerta = pipeline_templates.package("paper-cientifico").gate
    async with AsyncSessionLocal() as s:
        a = await s.get(ArticleModel, art.id)
        informe, _ = await evaluate_and_store(s, a, compuerta)
        assert "paper_type" not in informe.criteria and is_current(informe, a)
        a.paper_type = "design_proposal"
        assert not is_current(informe, a)
        nuevo, _ = await evaluate_and_store(s, a, compuerta)
        assert nuevo.criteria["paper_type"] == "design_proposal" and is_current(nuevo, a)


# ── AC22: límites de la petición ────────────────────────────────────────────

@pytest.mark.asyncio
@pytest.mark.parametrize("cuerpo", [
    {"paper_type": "revision_sistematica"},
    {"paper_type": ""},
    {"components": [{"name": f"c{i}"} for i in range(51)]},
    {"components": [{"name": "x" * 201}]},
    {"components": [{"name": "   "}]},
    {"components": [{"name": "Motor", "status": "hecho"}]},
])
async def test_peticiones_invalidas_no_corren_ningun_agente(db, lanzados, cuerpo):
    autora, proy, art = await _entorno()
    r = await _run(autora, proy, art, **cuerpo)
    assert r.status_code == 422, r.text
    assert lanzados == []


@pytest.mark.asyncio
async def test_los_limites_exactos_se_admiten(db, lanzados):
    autora, proy, art = await _entorno()
    lista = [{"name": "x" * 200}] + [{"name": f"c{i}"} for i in range(49)]
    r = await _run(autora, proy, art, paper_type="system_description", components=lista)
    assert r.status_code == 200, r.text
    assert len(lanzados[0]["components"]) == 50
