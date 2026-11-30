"""SPEC-043 / T31.3 — comprobación del RAG contra los mínimos de la plantilla (AC5).

Sin LLM ni red: el índice se sustituye por un doble que devuelve fragmentos por `doc_id`. Se vigila
que la cuenta es la **misma** de la abstención del Investigador, que la colección se deriva del
proyecto y que un índice caído no se presenta como «faltan fuentes».
"""
import inspect
from datetime import datetime
import os
import sys
from pathlib import Path

import pytest
import pytest_asyncio

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))

TEST_DB_PATH = (ROOT_DIR / "tests" / "test_planner_rag_readiness.db").resolve()
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{TEST_DB_PATH.as_posix()}"
os.environ.setdefault("DEBUG", "true")
os.environ.setdefault("SECRET_KEY", "ci-secret-not-for-prod")

from app.core.database import AsyncSessionLocal, Base, engine  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.models import ProjectModel, UserModel, UserRole  # noqa: E402
from app.modules.agents.adapters import investigador  # noqa: E402
from app.platform import library  # noqa: E402
from app.platform.capabilities import rag  # noqa: E402
from app.platform.capabilities.literature import evidence  # noqa: E402
from app.platform.planner import check_rag_readiness  # noqa: E402
from app.platform.planner import rag_readiness as mod  # noqa: E402
from app.platform.project_context import ProjectContext  # noqa: E402
from app.platform.projects import loader  # noqa: E402

PLAN = ["investigador", "redactor", "revisor", "formateador", "publicador"]
SIN_INVESTIGADOR = ["redactor", "revisor", "formateador", "publicador"]
TEXTO = "Este fragmento contiene suficientes palabras utiles para contar como contenido"


@pytest_asyncio.fixture
async def world():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    async with AsyncSessionLocal() as s:
        user = UserModel(email="autora@ejemplo.com", hashed_password=hash_password("Contrasena-1234"),
                         full_name="Autora", role=UserRole.REDACTOR, is_active=True)
        s.add(user)
        await s.commit()
        p1 = ProjectModel(name="P1", owner_id=user.id)
        p2 = ProjectModel(name="P2", owner_id=user.id)
        s.add_all([p1, p2])
        await s.commit()
        ids = {"p1": p1.id, "p2": p2.id}
    yield ids
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


@pytest.fixture
def indice(monkeypatch):
    """Fragmentos por doc_id; registra las colecciones consultadas."""
    estado = {"chunks": {}, "colecciones": [], "falla": False}

    async def list_doc_chunks(url, coleccion, doc_id, api_key=None):
        estado["colecciones"].append(coleccion)
        if estado["falla"]:
            raise ConnectionError("indice caido")
        return estado["chunks"].get(doc_id, [])

    monkeypatch.setattr(rag, "list_doc_chunks", list_doc_chunks)
    return estado


async def _citable(project, n, *, text_status="full_text"):
    async with AsyncSessionLocal() as s:
        return await library.add_document(
            s, project, title=f"Doc {n}", doi=f"10.1000/x{n}", verified=True,
            verification_method="doi_resolved", verified_at=datetime.utcnow(),
            curation_status="accepted", doc_id=f"rag-{n}", text_status=text_status,
        )


async def _check(project, plan=PLAN, min_sources=3, min_frag=3):
    async with AsyncSessionLocal() as s:
        return await check_rag_readiness(
            s, project, plan, research_agents={"investigador"},
            min_sources=min_sources, min_substantive_fragments=min_frag)


def _frag(n=1, section=None):
    return [{"text": TEXTO, "section": section, "chunk_index": i} for i in range(n)]


# ── AC5 ─────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_faltan_fuentes_dice_cuantas_y_la_accion(world, indice):
    p = world["p1"]
    await _citable(p, 1)
    indice["chunks"]["rag-1"] = _frag(5)
    r = await _check(p)
    assert not r.ready and r.applicable
    assert r.assessment.reason == "insufficient_verified_sources"
    assert "1 de 3 fuentes verificadas" in r.messages[0]
    assert r.assessment.missing_sources == 2
    assert any("PDF" in a and "DOI" in a and "autores" in a for a in r.actions)


@pytest.mark.asyncio
async def test_fuentes_ok_pero_sin_contenido_sustantivo(world, indice):
    p = world["p1"]
    for n in (1, 2, 3):
        await _citable(p, n)
        indice["chunks"][f"rag-{n}"] = _frag(1, section="references")  # solo bibliografía
    r = await _check(p)
    assert not r.ready
    assert r.assessment.sources_ok and not r.assessment.fragments_ok
    assert r.assessment.reason == "insufficient_substantive_content"
    assert "0 de 3 fragmentos sustantivos" in r.messages[0]


@pytest.mark.asyncio
async def test_solo_resumen_cuenta_como_un_fragmento(world, indice):
    p = world["p1"]
    for n in (1, 2, 3):
        await _citable(p, n, text_status="abstract_only")
        indice["chunks"][f"rag-{n}"] = _frag(10)
    r = await _check(p)
    assert r.assessment.substantive_fragments == 3 and r.ready
    r2 = await _check(p, min_frag=4)
    assert not r2.ready and "3 de 4 fragmentos" in r2.messages[0]


@pytest.mark.asyncio
async def test_alcanza_los_minimos_esta_listo(world, indice):
    p = world["p1"]
    for n in (1, 2, 3):
        await _citable(p, n)
        indice["chunks"][f"rag-{n}"] = _frag(2)
    r = await _check(p)
    assert r.ready and r.messages == [] and r.actions == []


@pytest.mark.asyncio
async def test_sin_investigador_no_aplica(world, indice):
    r = await _check(world["p1"], SIN_INVESTIGADOR)
    assert r.ready and not r.applicable
    assert indice["colecciones"] == []


@pytest.mark.asyncio
async def test_no_citables_no_cuentan(world, indice):
    p = world["p1"]
    async with AsyncSessionLocal() as s:
        await library.add_document(s, p, title="Sin verificar", doi="10.1000/z", verified=False,
                                   curation_status="accepted", doc_id="rag-z", text_status="full_text")
    indice["chunks"]["rag-z"] = _frag(9)
    r = await _check(p)
    assert r.assessment.verified_sources == 0 and r.assessment.substantive_fragments == 0


@pytest.mark.asyncio
async def test_indice_caido_no_es_faltan_fuentes(world, indice):
    p = world["p1"]
    await _citable(p, 1)
    indice["falla"] = True
    r = await _check(p)
    assert r.unavailable and not r.ready and r.assessment is None


# ── Aislamiento y misma cuenta ──────────────────────────────────────────────

@pytest.mark.asyncio
async def test_coleccion_derivada_del_proyecto_y_biblioteca_aislada(world, indice):
    p1, p2 = world["p1"], world["p2"]
    await _citable(p1, 1)
    indice["chunks"]["rag-1"] = _frag(3)
    await _check(p1)
    prefijo = ProjectContext(project_id=p1).slug + "__"
    assert indice["colecciones"] and all(c.startswith(prefijo) for c in indice["colecciones"])
    r2 = await _check(p2)  # otro proyecto: no ve la biblioteca del primero
    assert r2.assessment.verified_sources == 0


def test_no_recibe_nombre_de_coleccion():
    params = inspect.signature(check_rag_readiness).parameters
    assert not any("collection" in n or "coleccion" in n for n in params)


def test_misma_cuenta_que_el_investigador():
    # El Investigador y la comprobación previa comparten funciones, no copias.
    assert investigador._es_sustantivo is evidence.es_sustantivo
    src = inspect.getsource(investigador.run_investigador)
    assert "evidence.assess" in src and "evidence.contar_sustantivos" in src
    assert "evidence.assess" in inspect.getsource(mod)


def test_mismos_minimos_que_la_plantilla_que_lee_el_investigador():
    research = loader.load("alejandria-magazine").research
    assert investigador._min_sources() == research.min_sources
    assert investigador._min_substantive_fragments() == research.min_substantive_fragments


def test_la_comprobacion_no_usa_llm_ni_embeddings():
    src = inspect.getsource(mod)
    for prohibido in ("call_llm", "get_embedding", "semantic_search"):
        assert prohibido not in src


def test_orden_de_razones_igual_al_del_agente():
    a = evidence.assess(verified_sources=1, substantive_fragments=0, min_sources=3,
                        min_substantive_fragments=3)
    assert a.reason == "insufficient_verified_sources"  # fuentes antes que contenido
