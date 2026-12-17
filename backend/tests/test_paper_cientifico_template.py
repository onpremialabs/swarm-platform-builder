"""Proyecto «Paper científico» (SPEC-039 / T27.6 / AC7).

AC7: un proyecto nuevo creado desde «Paper científico» trae agentes, guías de reporte y un
flujo precargado en el Flow Designer. El brief (SPEC-033) se valida contra `reporting_guides` (T21.3) y
esta plantilla no lo inventa: ver `test_el_brief_no_se_declara_hasta_que_exista_spec_033`.
"""
import os
import shutil
import sys
from pathlib import Path

import pytest
import pytest_asyncio
import yaml
from httpx import ASGITransport, AsyncClient

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))

TEST_DB_PATH = (ROOT_DIR / "tests" / "test_paper_cientifico_template.db").resolve()
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{TEST_DB_PATH.as_posix()}"

from sqlalchemy import select  # noqa: E402

from app.core.database import AsyncSessionLocal, Base, engine  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.models import (  # noqa: E402
    AgentProfileModel, ProjectUseCaseType, SavedFlowModel, UserModel, UserRole,
)
from app.platform.projects import loader  # noqa: E402
from app.platform.projects.guides import (  # noqa: E402
    GuidesConfigError, guides_for_study_type, items_of, parse_guides, preloaded_flow,
    render_for_agent, study_type_options,
)

SLUG = "paper-cientifico"
RAIZ = loader.PROJECTS_ROOT / SLUG
SECUENCIA = ("investigador", "redactor", "revisor", "formateador", "publicador")


# ── (a) la plantilla se carga y valida ──────────────────────────────────────

def test_la_plantilla_se_carga_y_valida():
    paquete = loader.load(SLUG)
    assert paquete.slug == SLUG
    assert paquete.use_case_type == "paper_cientifico"
    assert paquete.graph.sequence == SECUENCIA
    assert [a.name for a in paquete.agents] == list(SECUENCIA)
    assert paquete.graph.loops[0].reviewer == "revisor"
    assert SLUG in loader.available_slugs()


def test_su_use_case_type_es_una_opcion_valida_del_enum():
    assert ProjectUseCaseType(loader.load(SLUG).use_case_type) is ProjectUseCaseType.PAPER_CIENTIFICO


def test_los_perfiles_son_propios_y_no_los_de_la_revista():
    paquete = loader.load(SLUG)
    revista = loader.load("publicaciones")
    for agente in SECUENCIA:
        ruta = paquete.profile_path(agente)
        assert ruta is not None and RAIZ in ruta.parents
        assert ruta.read_text(encoding="utf-8") != revista.profile_path(agente).read_text(encoding="utf-8")


def test_comparte_nombre_y_adaptador_con_la_revista_para_no_pisar_el_registro_global():
    """El registro de agentes del motor es global por nombre: si dos proyectos declaran el mismo
    nombre con distinto adaptador o capacidades, el último en registrarse gana."""
    paper = {a.name: a for a in loader.load(SLUG).agents}
    revista = {a.name: a for a in loader.load("publicaciones").agents}
    for nombre, agente in paper.items():
        assert nombre in revista
        assert (agente.entrypoint, agente.requires) == (revista[nombre].entrypoint, revista[nombre].requires)


def test_las_guias_son_reales_y_sin_items_transcritos():
    guias = {g.id: g for g in loader.load(SLUG).reporting_guides}
    assert {g.name for g in guias.values()} == {"CONSORT 2010", "PRISMA 2020", "STROBE"}
    for guia in guias.values():
        assert guia.reference.startswith("https://")
        assert guia.sections
    crudo = yaml.safe_load((RAIZ / "template.yaml").read_text(encoding="utf-8"))
    for entrada in crudo["reporting_guides"]:
        assert "items" not in entrada, "no se transcriben ítems de la guía oficial"


def test_el_brief_aun_no_se_declara_en_la_plantilla():
    """T21.1 (#516) añadió la columna `study_brief`; la plantilla sigue sin bloque `brief`.

    Este guardián solo cubre la plantilla. La API del brief (T21.3, #518) no declara bloque propio: usa `reporting_guides`. Si algún día se declara
    ahí, se actualiza aquí en la misma PR.
    """
    assert "brief" not in yaml.safe_load((RAIZ / "template.yaml").read_text(encoding="utf-8"))


# ── (b) errores de carga ────────────────────────────────────────────────────

@pytest.fixture
def copia(tmp_path):
    destino = tmp_path / SLUG
    shutil.copytree(RAIZ, destino)
    return destino


def _editar(copia: Path, cambio):
    ruta = copia / "template.yaml"
    datos = yaml.safe_load(ruta.read_text(encoding="utf-8"))
    cambio(datos)
    ruta.write_text(yaml.safe_dump(datos, allow_unicode=True), encoding="utf-8")


def test_la_copia_sin_tocar_carga(copia):
    assert loader.load_from(copia).slug == SLUG


def test_un_nodo_no_declarado_en_la_secuencia_falla_al_cargar(copia):
    _editar(copia, lambda d: d["graph"]["sequence"].append("fantasma"))
    with pytest.raises(loader.TemplateError, match="fantasma"):
        loader.load_from(copia)


def test_un_perfil_ausente_falla_al_cargar(copia):
    (copia / "agents" / "revisor.agent.md").unlink()
    with pytest.raises(loader.TemplateError, match="revisor"):
        loader.load_from(copia)


def test_una_capacidad_inexistente_falla_al_cargar(copia):
    _editar(copia, lambda d: d["agents"][0]["requires"].append("inexistente"))
    with pytest.raises(loader.TemplateError, match="inexistente"):
        loader.load_from(copia)


def test_una_guia_que_apunta_a_un_agente_no_declarado_falla_al_cargar(copia):
    _editar(copia, lambda d: d["reporting_guides"][0].update(agents=["fantasma"]))
    with pytest.raises(loader.TemplateError, match="fantasma"):
        loader.load_from(copia)


@pytest.mark.parametrize("malo", [
    "no es una lista",
    [{"id": "x", "name": "X", "study_type": "t", "reference": "r", "sections": [], "agents": ["redactor"]}],
    [{"id": "x", "name": "X", "study_type": "t", "sections": ["A"], "agents": ["redactor"]}],
    # T21.2: study_types ausente, vacío, mal formado o repetido; secciones repetidas.
    [{"id": "x", "name": "X", "study_type": "t", "reference": "r", "sections": ["A"], "agents": ["redactor"]}],
    [{"id": "x", "name": "X", "study_type": "t", "study_types": [], "reference": "r", "sections": ["A"], "agents": ["redactor"]}],
    [{"id": "x", "name": "X", "study_type": "t", "study_types": ["Mal Id"], "reference": "r", "sections": ["A"], "agents": ["redactor"]}],
    [{"id": "x", "name": "X", "study_type": "t", "study_types": ["a", "a"], "reference": "r", "sections": ["A"], "agents": ["redactor"]}],
    [{"id": "x", "name": "X", "study_type": "t", "study_types": ["a"], "reference": "r", "sections": ["A", "A"], "agents": ["redactor"]}],
])
def test_parse_guides_rechaza_bloques_mal_formados(malo):
    with pytest.raises(GuidesConfigError):
        parse_guides(malo, ["redactor"])


def test_se_ofrecen_solo_las_guias_aplicables_al_tipo_de_estudio():
    """SPEC-033 AC2: el catálogo viene del YAML y el tipo de estudio filtra las guías."""
    guias = loader.load(SLUG).reporting_guides
    assert study_type_options(guias) == ("rct", "systematic_review", "observational")
    assert [g.id for g in guides_for_study_type(guias, "rct")] == ["consort"]
    assert [g.id for g in guides_for_study_type(guias, "observational")] == ["strobe"]
    assert guides_for_study_type(guias, "desconocido") == ()


def test_los_items_asociados_son_los_grupos_de_la_guia_elegida():
    guia = guides_for_study_type(loader.load(SLUG).reporting_guides, "systematic_review")[0]
    items = items_of(guia)
    assert [i.section for i in items] == list(guia.sections)
    assert items[0].ref == "prisma:Title" and {i.guide_id for i in items} == {"prisma"}


def test_un_study_type_inexistente_en_la_plantilla_no_ofrece_nada_y_uno_mal_escrito_falla(copia):
    _editar(copia, lambda d: d["reporting_guides"][0].update(study_types=["RCT"]))
    with pytest.raises(loader.TemplateError, match="study_types"):
        loader.load_from(copia)


def test_la_guia_se_anexa_solo_a_los_agentes_a_los_que_apunta():
    guias = loader.load(SLUG).reporting_guides
    assert "CONSORT 2010" in render_for_agent(guias, "revisor")
    assert render_for_agent(guias, "publicador") == ""


def test_el_flujo_precargado_sale_de_la_secuencia_de_la_plantilla():
    flujo = preloaded_flow(loader.load(SLUG))
    assert flujo["flow_sequence"] == list(SECUENCIA)
    assert [n["data"]["agentId"] for n in flujo["nodes"]] == list(SECUENCIA)
    assert [(e["source"], e["target"]) for e in flujo["edges"]] == [
        (f"node-{a}", f"node-{b}") for a, b in zip(SECUENCIA, SECUENCIA[1:])
    ]


# ── (c) crear un proyecto desde la plantilla ────────────────────────────────

@pytest_asyncio.fixture
async def db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


@pytest.fixture
def client():
    from app.main import app

    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _crear_proyecto(client, use_case_type: str):
    async with AsyncSessionLocal() as session:
        session.add(UserModel(
            email="autora@example.test", hashed_password=hash_password("Contrasena-1234"),
            full_name="Autora", role=UserRole.ADMIN, is_active=True,
        ))
        await session.commit()
    async with client as ac:
        login = await ac.post("/api/v1/auth/login",
                              json={"email": "autora@example.test", "password": "Contrasena-1234"})
        assert login.status_code == 200, login.text
        resp = await ac.post(
            "/api/v1/projects", json={"name": "Mi paper", "use_case_type": use_case_type},
            headers={"Authorization": f"Bearer {login.json()['access_token']}"},
        )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


async def _perfiles_y_flujos(project_id):
    async with AsyncSessionLocal() as session:
        perfiles = (await session.execute(
            select(AgentProfileModel).where(AgentProfileModel.project_id == project_id)
        )).scalars().all()
        flujos = (await session.execute(
            select(SavedFlowModel).where(SavedFlowModel.project_id == project_id)
        )).scalars().all()
    return perfiles, flujos


@pytest.mark.asyncio
async def test_crear_un_proyecto_paper_siembra_agentes_guias_y_flujo(db, client):
    from uuid import UUID

    perfiles, flujos = await _perfiles_y_flujos(UUID(await _crear_proyecto(client, "paper_cientifico")))

    por_slug = {p.slug: p for p in perfiles}
    assert set(por_slug) == set(SECUENCIA)
    assert "manuscrito" in por_slug["redactor"].content.lower()
    # guías de reporte anexadas a los perfiles a los que apuntan
    for agente in ("redactor", "revisor"):
        assert "PRISMA 2020" in por_slug[agente].content
    assert "Guías de reporte" not in por_slug["publicador"].content
    # flujo precargado en el Flow Designer
    assert len(flujos) == 1
    assert flujos[0].flow_sequence == list(SECUENCIA)
    assert len(flujos[0].nodes) == 5 and len(flujos[0].edges) == 4


@pytest.mark.asyncio
async def test_un_proyecto_custom_sigue_naciendo_vacio(db, client):
    from uuid import UUID

    perfiles, flujos = await _perfiles_y_flujos(UUID(await _crear_proyecto(client, "custom")))
    assert perfiles == [] and flujos == []


# ── (d) paridad: la revista no cambia ───────────────────────────────────────

def test_la_revista_sigue_cargando_con_su_forma_y_sin_guias():
    from app.modules.agents.domain import pipeline_templates

    paquete = pipeline_templates.package()
    assert paquete.slug == "publicaciones"
    assert paquete.graph.sequence == SECUENCIA
    assert pipeline_templates.review_loop().max_loops == 3
    assert paquete.reporting_guides == ()
    assert paquete.use_case_type == "publicaciones"


def test_cada_use_case_type_de_plantilla_es_unico():
    tipos = [p.use_case_type for p in loader.load_all()]
    assert len(tipos) == len(set(tipos))
    assert loader.slug_for_use_case("publicaciones") == "publicaciones"
    assert loader.slug_for_use_case("custom") is None


@pytest.mark.asyncio
async def test_sembrar_la_revista_no_cambia(db):
    """Los perfiles sembrados de Publicaciones no reciben bloque de guías."""
    from app.shared.agents_seed import _publicaciones_agents

    agentes = _publicaciones_agents()
    assert [a["slug"] for a in agentes] == list(SECUENCIA)
    assert all("Guías de reporte" not in a["content"] for a in agentes)
