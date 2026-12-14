"""Cada proyecto usa SU plantilla (T27.6c, #713).

Hasta #713 el motor leía `pipeline_templates.package()` —la plantilla de la revista— en todas partes:
un proyecto «Paper científico» tenía sus perfiles y su flujo, pero la compuerta, el bucle, la
abstención del Investigador, las reglas del Flow Designer, el planificador y la exportación
eran los de Publicaciones. Aquí se comprueba, pieza a pieza, que cada una pregunta por la
plantilla del proyecto del artículo (con un espía sobre `pipeline_templates.package`) y que el
resultado es el de esa plantilla (donde las dos difieren de verdad: el catálogo de exportación).
"""
import os
import re
import sys
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))

TEST_DB_PATH = (ROOT_DIR / "tests" / "test_project_template_registry.db").resolve()
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{TEST_DB_PATH.as_posix()}"

from fastapi import HTTPException  # noqa: E402
from sqlalchemy import select  # noqa: E402

from app.core.database import AsyncSessionLocal, Base, engine  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.models import (  # noqa: E402
    ProjectModel, ProjectUseCaseType, SavedFlowModel, UserModel, UserRole,
)
from app.modules.agents.domain import pipeline_templates  # noqa: E402
from app.platform.projects import loader, resolution  # noqa: E402

PAPER = "paper-cientifico"
REVISTA = "publicaciones"
APP = ROOT_DIR / "app"


@pytest.fixture
def espia(monkeypatch):
    """Registra con qué `slug` se pide cada plantilla; devuelve el paquete real."""
    pedidos: list = []
    real = pipeline_templates.package

    def package(slug=None):
        pedidos.append(slug)
        return real(slug)

    monkeypatch.setattr(pipeline_templates, "package", package)
    return pedidos


@pytest_asyncio.fixture
async def db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


async def _proyecto(use_case: ProjectUseCaseType):
    async with AsyncSessionLocal() as session:
        proyecto = ProjectModel(name="P", description="", use_case_type=use_case,
                                owner_id=None, is_system=False)
        session.add(proyecto)
        await session.commit()
        await session.refresh(proyecto)
        return proyecto.id


# ── resolución proyecto → plantilla ─────────────────────────────────────────

def test_el_use_case_type_elige_su_plantilla_y_el_resto_cae_en_la_revista():
    assert resolution.slug_for_use_case(ProjectUseCaseType.PAPER_CIENTIFICO) == PAPER
    assert resolution.slug_for_use_case("publicaciones") == REVISTA
    for sin_plantilla in (ProjectUseCaseType.CUSTOM, "desarrollo", None):
        assert resolution.slug_for_use_case(sin_plantilla) == resolution.DEFAULT_SLUG == REVISTA


@pytest.mark.asyncio
async def test_slug_de_un_proyecto_y_de_un_articulo(db):
    paper = await _proyecto(ProjectUseCaseType.PAPER_CIENTIFICO)
    custom = await _proyecto(ProjectUseCaseType.CUSTOM)
    async with AsyncSessionLocal() as session:
        assert await resolution.slug_for_project(session, paper) == PAPER
        assert await resolution.slug_for_project(session, custom) == REVISTA
        assert await resolution.slug_for_project(session, None) == REVISTA
        assert await resolution.slug_for_project(session, uuid.uuid4()) == REVISTA   # inexistente
        assert await resolution.slug_for_article(session, SimpleNamespace(project_id=paper)) == PAPER
    assert await resolution.slug_for_project_id(paper) == PAPER


def test_slug_from_state_sin_slug_es_la_revista():
    assert resolution.slug_from_state({}) == REVISTA
    assert resolution.slug_from_state(None) == REVISTA
    assert resolution.slug_from_state({"project_slug": PAPER}) == PAPER


def test_register_project_da_de_alta_los_agentes_de_ese_proyecto():
    pipeline_templates.register_project(PAPER)
    pipeline_templates.register_project(PAPER)   # idempotente
    pipeline_templates.register_project()        # por defecto, la revista
    assert pipeline_templates.package(PAPER).slug == PAPER and pipeline_templates.package().slug == REVISTA
    assert pipeline_templates.review_loop(PAPER).reviewer == "revisor"
    assert pipeline_templates.loops(PAPER) == pipeline_templates.graph_spec(PAPER).loops


def test_la_plantilla_del_paper_declara_ya_gate_research_y_planner():
    paquete = loader.load(PAPER)
    assert paquete.gate is not None
    assert paquete.research.min_sources >= 1
    assert paquete.planner.context_max_turns >= 1


# ── cada pieza usa la plantilla del proyecto ────────────────────────────────

def test_abstencion_del_investigador_lee_la_plantilla_del_estado(espia):
    from app.modules.agents.adapters import investigador as inv

    estado = {"project_slug": PAPER}
    inv._min_sources(estado)
    inv._min_substantive_fragments(estado)
    inv._max_subqueries(estado)
    assert espia == [PAPER] * 3
    espia.clear()
    inv._min_sources({})                      # sin slug: Publicaciones, como antes
    assert espia == [REVISTA]


@pytest.mark.asyncio
async def test_compuerta_del_publicador_usa_la_plantilla_del_estado(monkeypatch):
    """Con una plantilla sin `gate:` el Publicador publica sin compuerta, y solo para el proyecto que la usa."""
    from app.modules.agents.adapters import publicador

    real = pipeline_templates.package
    sin_gate = SimpleNamespace(gate=None)
    monkeypatch.setattr(pipeline_templates, "package", lambda slug=None: sin_gate if slug == PAPER else real(slug))
    mensajes: list = []
    articulo = SimpleNamespace(status=None, published_at=None)

    resultado = await publicador._apply_gate(
        None, articulo, {"project_slug": PAPER}, lambda m, *a, **k: mensajes.append(m))
    assert resultado == (False, [])
    assert "no declara compuerta" in mensajes[0]


def test_bucle_de_revision_y_registro_usan_el_slug_de_la_ejecucion(espia):
    from app.modules.agents.application import use_cases

    use_cases.route_after_revisor({"project_slug": PAPER, "loop_count": 0, "approval_score": 100.0})
    assert espia[-1] == PAPER

    espia.clear()
    use_cases.Orchestrator.compile_graph(["investigador", "redactor"], PAPER)
    assert espia and set(espia) == {PAPER}          # registro y bucles del paper, ninguno de la revista
    espia.clear()
    use_cases.Orchestrator.compile_graph(["investigador"])   # sin slug: la revista
    assert set(espia) == {None}


@pytest.mark.asyncio
async def test_agotar_vueltas_consulta_el_bucle_del_proyecto(db, espia):
    from app.modules.agents.application import use_cases

    await use_cases._halt_for_human_review(
        uuid.uuid4(), {"project_slug": PAPER, "loop_count": 0}, ["investigador"])
    assert PAPER in espia


@pytest.mark.asyncio
async def test_reglas_del_flow_designer_son_las_del_proyecto(db, espia):
    from app.routers import flows

    paper = await _proyecto(ProjectUseCaseType.PAPER_CIENTIFICO)
    async with AsyncSessionLocal() as session:
        reglas = await flows.flow_rules({"user_id": "x"}, session, str(paper))
        assert espia[-1] == PAPER and reglas == loader.load(PAPER).flow_rules.as_dict()
        await flows.flow_rules({"user_id": "x"}, session, None)
        assert espia[-1] == REVISTA
        await flows.flow_rules({"user_id": "x"}, session, "no-es-un-uuid")   # no revienta
        assert espia[-1] == REVISTA

    flows._reject_invalid([], [], [], PAPER)
    assert espia[-1] == PAPER


@pytest.mark.asyncio
async def test_fuentes_de_literatura_del_proyecto(db, espia):
    from app.platform.project_context import ProjectContext
    from app.routers import agents

    paper = await _proyecto(ProjectUseCaseType.PAPER_CIENTIFICO)
    async with AsyncSessionLocal() as session:
        fuentes = await agents._project_sources(session, ProjectContext(project_id=paper))
    assert espia == [PAPER]
    assert fuentes == list(loader.load(PAPER).research.sources)


@pytest.mark.asyncio
async def test_catalogo_y_planificador_del_proyecto(db, espia, monkeypatch):
    from app.platform.project_context import ProjectContext
    from app.routers import agents

    async def listo(*a, **k):
        return SimpleNamespace(ready=True, messages=[])

    import app.platform.planner as planner
    monkeypatch.setattr(planner, "check_rag_readiness", listo)
    paper = await _proyecto(ProjectUseCaseType.PAPER_CIENTIFICO)
    contexto = ProjectContext(project_id=paper)
    async with AsyncSessionLocal() as session:
        catalogo, _ = await agents._catalogo_y_rag(session, contexto, ["investigador"])
        assert await agents._rag_notes_for_context(session, contexto) == []
    assert espia == [PAPER, PAPER]
    assert tuple(catalogo.template_sequence) == loader.load(PAPER).graph.sequence


def test_exportacion_formatos_y_catalogo_son_los_del_proyecto():
    from app.routers import articles

    # Donde las dos plantillas difieren de verdad: la revista exporta docx, el paper no...
    assert "docx" in articles._declared_formats(REVISTA)
    assert "docx" not in articles._declared_formats(PAPER)
    assert articles._declared_formats() == articles._declared_formats(REVISTA)
    # ...y el catálogo de plantillas LaTeX es el del paper, no el de la revista.
    assert articles._resolve_template("two-column", "latex", PAPER).id == "two-column"
    with pytest.raises(HTTPException) as error:
        articles._resolve_template("two-column", "latex", REVISTA)
    assert error.value.status_code == 422
    assert [t["id"] for t in articles._templates_info(REVISTA)] == ["generic"]
    assert "two-column" in [t["id"] for t in articles._templates_info(PAPER)]
    assert {t["id"] for t in articles._official_templates_info(PAPER)} == {"ieee-conference"}
    assert articles._official_templates_info(REVISTA) == []


@pytest.mark.asyncio
async def test_modo_de_exportacion_usa_la_compuerta_del_proyecto_del_articulo(db, espia):
    from app.models import ArticleStatus
    from app.routers import articles

    paper = await _proyecto(ProjectUseCaseType.PAPER_CIENTIFICO)
    articulo = SimpleNamespace(project_id=paper, status=ArticleStatus.DRAFT, body="x", id=uuid.uuid4())
    async with AsyncSessionLocal() as session:
        modo = await articles._export_mode(session, articulo)
    assert espia == [PAPER]
    assert modo.draft   # el paper declara compuerta y el borrador no la ha pasado


def test_los_cuatro_sitios_de_la_compuerta_del_router_de_articulos_piden_la_del_articulo():
    fuente = (APP / "routers" / "articles.py").read_text(encoding="utf-8")
    lecturas = re.findall(r"pipeline_templates\.package\([^\n]*\)\.gate", fuente)
    assert len(lecturas) == 4
    assert all("slug_for_article(session, article)" in lectura for lectura in lecturas)


# ── estructural: nadie vuelve a leer la plantilla de la revista a ciegas ────

def test_ningun_sitio_del_motor_vuelve_a_leer_la_revista_sin_decirlo():
    """`pipeline_templates.package()` / `review_loop()` / `loops()` sin argumento solo se admiten en dos alias de
    compatibilidad de `use_cases` (`MAX_REVIEW_LOOPS`, `_next_after_revisor`)."""
    prohibidos = re.compile(r"pipeline_templates\.(package|review_loop|loops|graph_spec)\(\)")
    ofensores = []
    for ruta in APP.rglob("*.py"):
        rel = ruta.relative_to(APP).as_posix()
        for numero, linea in enumerate(ruta.read_text(encoding="utf-8").splitlines(), 1):
            if not prohibidos.search(linea) or linea.lstrip().startswith(("#", '"', "`")):
                continue
            if rel == "modules/agents/application/use_cases.py" and (
                    "MAX_REVIEW_LOOPS =" in linea or "next_after(flow" in linea):
                continue
            if rel == "platform/projects/resolution.py":
                continue
            ofensores.append(f"{rel}:{numero}: {linea.strip()}")
    assert not ofensores, "\n".join(ofensores)


# ── efecto lateral de seed_preloaded_flow ───────────────────────────────────

@pytest.fixture
def client():
    from app.main import app
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _crear_por_api(client, use_case_type: str):
    async with AsyncSessionLocal() as session:
        session.add(UserModel(
            email="autora@example.test", hashed_password=hash_password("Contrasena-1234"),
            full_name="Autora", role=UserRole.ADMIN, is_active=True,
        ))
        await session.commit()
    async with client as ac:
        login = await ac.post("/api/v1/auth/login",
                              json={"email": "autora@example.test", "password": "Contrasena-1234"})
        resp = await ac.post("/api/v1/projects", json={"name": "P", "use_case_type": use_case_type},
                             headers={"Authorization": f"Bearer {login.json()['access_token']}"})
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


@pytest.mark.asyncio
async def test_seed_preloaded_flow_a_un_proyecto_revista_por_api_es_su_propio_flujo(db, client):
    """Efecto lateral aceptado y fijado: un proyecto `publicaciones` creado por API recibe el flujo
    de SU plantilla (la revista), válido contra SUS reglas; uno `custom` sigue naciendo sin flujo, y una
    segunda siembra no duplica."""
    from app.platform.flow_validation import blocking, validate_flow
    from app.shared.agents_seed import seed_preloaded_flow

    project_id = uuid.UUID(await _crear_por_api(client, "publicaciones"))
    async with AsyncSessionLocal() as session:
        flujos = (await session.execute(
            select(SavedFlowModel).where(SavedFlowModel.project_id == project_id))).scalars().all()
    assert len(flujos) == 1
    paquete = loader.load(REVISTA)
    assert flujos[0].flow_sequence == list(paquete.graph.sequence)
    assert flujos[0].name == f"Flujo {paquete.name}"
    assert not blocking(validate_flow(flujos[0].nodes, flujos[0].edges, paquete.flow_rules,
                                      flujos[0].flow_sequence))
    assert await seed_preloaded_flow(project_id, flujos[0].author_id,
                                     ProjectUseCaseType.PUBLICACIONES) is False   # idempotente

    custom = await _proyecto(ProjectUseCaseType.CUSTOM)
    assert await seed_preloaded_flow(custom, flujos[0].author_id, ProjectUseCaseType.CUSTOM) is False
