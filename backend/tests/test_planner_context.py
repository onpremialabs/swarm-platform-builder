"""SPEC-043 / T31.9 — agente conversacional de contexto (AC6, AC14). LLM simulado.

Se vigila lo que el spec exige: el contexto que valida solo lleva citas literales de la
persona; el que no valida **no pasa** (campos vacíos, JSON roto, respuestas inventadas) y no se
rellenan huecos; el tope de turnos y la caducidad son de la plantilla y se validan al cargarla.
"""
import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest
import pytest_asyncio
from sqlalchemy import select

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))
sys.path.insert(0, str(ROOT_DIR / "tests"))

TEST_DB_PATH = (ROOT_DIR / "tests" / "test_planner_context.db").resolve()
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{TEST_DB_PATH.as_posix()}"
os.environ.setdefault("DEBUG", "true")
os.environ.setdefault("SECRET_KEY", "ci-secret-not-for-prod")

from app.core.database import AsyncSessionLocal, Base, engine  # noqa: E402
from app.models import ArticleModel, ArticleStatus  # noqa: E402
from app.models.context_conversation import ContextConversationModel  # noqa: E402
from app.platform import retention  # noqa: E402
from app.platform.planner import context_agent, context_service  # noqa: E402
from app.platform.planner.config import (  # noqa: E402
    DEFAULT_CONTEXT_MAX_TURNS, PlannerConfig, PlannerConfigError, parse_planner,
)
from app.platform.planner.context_agent import (  # noqa: E402
    ContextAgentUnavailable, validate_context,
)
from app.platform.projects import loader  # noqa: E402

DICHO = ["Quiero hablar del aislamiento térmico con aerogeles", "aerogel, sílice",
         "Usa el formato APA por favor"]

CONTEXTO_OK = {
    "focus": "aislamiento térmico con aerogeles",
    "keywords": ["aerogel", "sílice"],
    "scientific_format": {"value": "apa", "quote": "formato APA"},
}


def cierre(contexto, reply="Listo"):
    return json.dumps({"reply": reply, "closed": True, "context": contexto})


def abierto(reply="¿Cuál es el enfoque?"):
    return json.dumps({"reply": reply, "closed": False})


class FakeLLM:
    def __init__(self, *respuestas):
        self.respuestas = list(respuestas)
        self.llamadas = []

    async def __call__(self, prompt, **kw):
        self.llamadas.append({"prompt": prompt, **kw})
        r = self.respuestas.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


@pytest.fixture
def llm(monkeypatch):
    def poner(*respuestas):
        f = FakeLLM(*respuestas)
        monkeypatch.setattr(context_agent, "call_llm", f)
        return f
    return poner


# ── Plantilla: tope y caducidad declarados y validados ──────────────────────

def test_la_plantilla_declara_tope_y_caducidad():
    cfg = loader.load("alejandria-magazine").planner
    assert cfg.context_max_turns >= 1 and cfg.context_ttl_minutes >= 1
    assert "context_max_turns" in (ROOT_DIR / "projects" / "alejandria-magazine"
                                   / "template.yaml").read_text(encoding="utf-8")


def test_sin_bloque_planner_hay_valores_por_defecto():
    assert parse_planner(None).context_max_turns == DEFAULT_CONTEXT_MAX_TURNS


@pytest.mark.parametrize("crudo", [
    {"context_max_turns": 0}, {"context_max_turns": -1}, {"context_ttl_minutes": "abc"},
    {"context_max_turns": True}, {"context_ttl_minutes": 1.5}, {"max_turnos": 3}, ["x"],
])
def test_un_valor_roto_falla_al_cargar(crudo):
    with pytest.raises(PlannerConfigError):
        parse_planner(crudo)


def test_el_loader_convierte_el_error_en_template_error(tmp_path):
    import shutil
    origen = loader.PROJECTS_ROOT / "alejandria-magazine"
    destino = tmp_path / "alejandria-magazine"
    shutil.copytree(origen, destino)
    plantilla = destino / "template.yaml"
    texto = plantilla.read_text(encoding="utf-8").replace(
        "context_max_turns: 8", "context_max_turns: 0")
    plantilla.write_text(texto, encoding="utf-8")
    with pytest.raises(loader.TemplateError, match="context_max_turns"):
        loader.load_from(destino)


# ── Validación del contexto (AC14) ──────────────────────────────────────────

def test_un_contexto_con_citas_literales_valida():
    v = validate_context(CONTEXTO_OK, DICHO)
    assert v.valid
    assert v.context["focus"] == "aislamiento térmico con aerogeles"
    assert v.context["keywords"] == ["aerogel", "sílice"]
    assert v.context["scientific_format"] == "apa"


def test_la_respuesta_inventada_no_pasa():
    inventado = {**CONTEXTO_OK, "focus": "computación cuántica aplicada"}
    v = validate_context(inventado, DICHO)
    assert not v.valid and v.context is None
    assert any(i.code == "not_literal" and i.field == "focus" for i in v.issues)


def test_un_formato_que_no_figura_en_la_cita_no_pasa():
    malo = {**CONTEXTO_OK, "scientific_format": {"value": "ieee", "quote": "formato APA"}}
    assert not validate_context(malo, DICHO).valid


def test_formato_desconocido_no_pasa():
    malo = {**CONTEXTO_OK, "scientific_format": {"value": "mla", "quote": "formato APA"}}
    assert any(i.code == "unknown_format" for i in validate_context(malo, DICHO).issues)


@pytest.mark.parametrize("campo,valor", [
    ("focus", ""), ("focus", "   "), ("keywords", []), ("keywords", [""]),
    ("keywords", "aerogel"), ("scientific_format", None), ("scientific_format", "apa"),
])
def test_campos_vacios_o_mal_formados_no_pasan(campo, valor):
    assert not validate_context({**CONTEXTO_OK, campo: valor}, DICHO).valid


@pytest.mark.parametrize("raw", [None, "texto", [], 3])
def test_un_contexto_que_no_es_objeto_no_pasa(raw):
    assert not validate_context(raw, DICHO).valid


def test_no_se_rellenan_huecos():
    v = validate_context({"focus": CONTEXTO_OK["focus"]}, DICHO)
    assert not v.valid and set(v.missing_fields) == {"keywords", "scientific_format"}


def test_descartar_exige_cita_literal_de_la_persona():
    parcial = {"focus": CONTEXTO_OK["focus"], "keywords": CONTEXTO_OK["keywords"]}
    inventado = {**parcial, "discarded": [{"field": "scientific_format", "quote": "no quiero formato"}]}
    assert not validate_context(inventado, DICHO).valid
    dicho = DICHO[:2] + ["no quiero formato, da igual"]
    ok = validate_context(inventado, dicho)
    assert ok.valid and ok.context["scientific_format"] is None
    assert ok.context["discarded"] == [{"field": "scientific_format", "quote": "no quiero formato"}]


def test_valor_y_descarte_a_la_vez_es_conflicto():
    c = {**CONTEXTO_OK, "discarded": [{"field": "focus", "quote": "aerogel"}]}
    assert any(i.code == "conflicting_field" for i in validate_context(c, DICHO).issues)


def test_las_respuestas_a_preguntas_tambien_son_literales():
    ok = validate_context({**CONTEXTO_OK, "answers": {"¿público?": "aerogel"}}, DICHO)
    assert ok.valid and ok.context["answers"] == {"¿público?": "aerogel"}
    assert not validate_context({**CONTEXTO_OK, "answers": {"¿público?": "expertos"}}, DICHO).valid


# ── Turno del agente ────────────────────────────────────────────────────────

async def turno(turns, msg, n, max_turns=5, **kw):
    return await context_agent.run_turn(
        turns, msg, user_turns_after=n, max_turns=max_turns, article={"title": "T"}, **kw)


@pytest.mark.asyncio
async def test_un_turno_sin_cierre_sigue_abierto(llm):
    llm(abierto("¿Qué enfoque?"))
    r = await turno([], "Hola", 1)
    assert r.status == "open" and r.reply == "¿Qué enfoque?" and r.context is None


@pytest.mark.asyncio
async def test_el_cierre_valido_deja_el_contexto_listo(llm):
    llm(cierre(CONTEXTO_OK))
    previos = [{"role": "user", "text": DICHO[0]}, {"role": "agent", "text": "?"},
               {"role": "user", "text": DICHO[1]}]
    r = await turno(previos, DICHO[2], 3)
    assert r.status == "ready" and r.context["keywords"] == ["aerogel", "sílice"]


@pytest.mark.asyncio
async def test_un_cierre_inventado_no_pasa_y_pregunta_lo_que_falta(llm):
    llm(cierre({**CONTEXTO_OK, "focus": "otra cosa que nadie dijo"}, reply="Todo listo"))
    previos = [{"role": "user", "text": DICHO[0]}, {"role": "user", "text": DICHO[1]}]
    r = await turno(previos, DICHO[2], 3)
    assert r.status == "open" and r.context is None
    assert "Todo listo" not in r.reply
    assert r.issues and r.issues[0].code == "not_literal"


@pytest.mark.asyncio
async def test_json_no_valido_no_pasa_y_sigue(llm):
    llm("esto no es JSON")
    r = await turno([], "Hola", 1)
    assert r.status == "open" and r.issues[0].code == "invalid_json" and r.context is None


@pytest.mark.asyncio
async def test_agotado_el_tope_termina_con_error_y_motivo(llm):
    llm(cierre({"focus": "", "keywords": []}))
    r = await turno([], "Hola", 3, max_turns=3)
    assert r.status == "failed" and r.context is None
    assert "3 turnos" in r.reason and "missing_field" in r.reason or "empty_field" in r.reason


@pytest.mark.asyncio
async def test_agotado_el_tope_sin_cierre_tambien_falla(llm):
    llm(abierto())
    r = await turno([], "Hola", 2, max_turns=2)
    assert r.status == "failed" and r.reason


@pytest.mark.asyncio
async def test_llm_caido_levanta_sin_inventar_contexto(llm):
    llm(RuntimeError("sin conexión"))
    with pytest.raises(ContextAgentUnavailable):
        await turno([], "Hola", 1)


@pytest.mark.asyncio
async def test_modelo_y_temperatura_salen_de_la_cascada(llm):
    f = llm(abierto())
    ajustes = {"context": {"model": "modelo-x", "temperature": 0.7}}
    await turno([], "Hola", 1, agent_settings=ajustes)
    kw = f.llamadas[0]
    assert kw["temperature"] == 0.7
    assert kw["model"] == context_agent.resolve_agent_model("context", ajustes)


@pytest.mark.asyncio
async def test_sin_ajuste_se_usa_temperatura_baja_y_se_pasa_el_rag(llm):
    f = llm(abierto())
    await turno([], "Hola", 1, rag_notes=["1 de 3 fuentes verificadas."])
    assert f.llamadas[0]["temperature"] is not None
    assert "1 de 3 fuentes verificadas." in f.llamadas[0]["prompt"]


def test_el_planificador_no_importa_agentes_concretos():
    for nombre in ("context_agent", "context_service", "config"):
        texto = (ROOT_DIR / "app" / "platform" / "planner" / f"{nombre}.py").read_text(encoding="utf-8")
        assert "modules.agents" not in texto and "adapters" not in texto


# ── Servicio y persistencia ─────────────────────────────────────────────────

@pytest_asyncio.fixture
async def db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


async def _articulo():
    from test_project_isolation import _proyecto, _usuario

    user = await _usuario("ctx@ejemplo.com")
    proyecto = await _proyecto("P", owner_id=user.id)
    async with AsyncSessionLocal() as s:
        art = ArticleModel(title="Aerogeles", body="", author_id=user.id,
                           project_id=proyecto.id, status=ArticleStatus.DRAFT)
        s.add(art)
        await s.commit()
        await s.refresh(art)
    return user, proyecto, art


async def _turno_svc(art, user, proyecto, msg, cfg=PlannerConfig(3, 30), **kw):
    async with AsyncSessionLocal() as s:
        return await context_service.handle_turn(
            s, article_id=art.id, project_id=proyecto.id, user_id=user.id, message=msg,
            config=cfg, article={"title": art.title}, **kw)


@pytest.mark.asyncio
async def test_la_conversacion_se_persiste_con_rol_texto_modelo_y_fecha(db, llm):
    user, proyecto, art = await _articulo()
    llm(abierto("¿Enfoque?"))
    r = await _turno_svc(art, user, proyecto, "Hola")
    assert r.status == "open" and r.user_turns == 1 and r.max_turns == 3
    async with AsyncSessionLocal() as s:
        conv = (await s.execute(select(ContextConversationModel))).scalars().one()
    assert [t["role"] for t in conv.turns] == ["user", "agent"]
    assert conv.turns[0]["text"] == "Hola" and conv.turns[1]["model"] and conv.turns[1]["at"]
    assert conv.context is None


@pytest.mark.asyncio
async def test_de_abierto_a_listo_y_el_contexto_se_guarda_validado(db, llm):
    user, proyecto, art = await _articulo()
    llm(abierto(), abierto(), cierre(CONTEXTO_OK))
    await _turno_svc(art, user, proyecto, DICHO[0])
    await _turno_svc(art, user, proyecto, DICHO[1])
    r = await _turno_svc(art, user, proyecto, DICHO[2])
    assert r.status == "ready" and r.context["scientific_format"] == "apa"
    # Un `ready` no se pisa en silencio.
    with pytest.raises(context_service.ContextConversationClosed):
        await _turno_svc(art, user, proyecto, "otra cosa")


@pytest.mark.asyncio
async def test_el_tope_de_turnos_de_la_plantilla_termina_la_conversacion(db, llm):
    user, proyecto, art = await _articulo()
    llm(abierto(), abierto())
    await _turno_svc(art, user, proyecto, "uno", PlannerConfig(2, 30))
    r = await _turno_svc(art, user, proyecto, "dos", PlannerConfig(2, 30))
    assert r.status == "failed" and "2 turnos" in r.reason and r.context is None


@pytest.mark.asyncio
async def test_una_conversacion_caducada_falla_y_la_siguiente_abre_otra(db, llm):
    user, proyecto, art = await _articulo()
    f = llm(abierto(), abierto())
    ahora = datetime.utcnow()
    await _turno_svc(art, user, proyecto, "uno", now=ahora)
    tarde = ahora + timedelta(minutes=31)
    r = await _turno_svc(art, user, proyecto, "llego tarde", now=tarde)
    assert r.status == "failed" and r.reason.startswith("expired")
    assert len(f.llamadas) == 1, "el mensaje tardío no se procesa"
    r2 = await _turno_svc(art, user, proyecto, "empiezo de nuevo", now=tarde)
    assert r2.status == "open" and r2.user_turns == 1
    async with AsyncSessionLocal() as s:
        assert len((await s.execute(select(ContextConversationModel))).scalars().all()) == 2


@pytest.mark.asyncio
async def test_si_el_llm_cae_no_se_consume_turno_ni_queda_conversacion(db, llm):
    user, proyecto, art = await _articulo()
    llm(RuntimeError("caído"))
    with pytest.raises(ContextAgentUnavailable):
        await _turno_svc(art, user, proyecto, "Hola")
    async with AsyncSessionLocal() as s:
        assert (await s.execute(select(ContextConversationModel))).scalars().all() == []


@pytest.mark.asyncio
async def test_la_purga_borra_las_conversaciones_viejas(db, llm):
    user, proyecto, art = await _articulo()
    llm(abierto(), abierto())
    await _turno_svc(art, user, proyecto, "viejo", now=datetime.utcnow() - timedelta(days=60))
    await _turno_svc(art, user, proyecto, "nuevo", now=datetime.utcnow() - timedelta(days=60, minutes=-40))
    async with AsyncSessionLocal() as s:
        # fuerza una vieja y una reciente
        convs = (await s.execute(select(ContextConversationModel))).scalars().all()
        convs[0].updated_at = datetime.utcnow() - timedelta(days=60)
        if len(convs) > 1:
            convs[1].updated_at = datetime.utcnow()
        await s.commit()
        n_total = len(convs)
    async with AsyncSessionLocal() as s:
        res = await retention.purge(s, apply=True)
    assert res.counts["context_conversations"] == 1
    async with AsyncSessionLocal() as s:
        assert len((await s.execute(select(ContextConversationModel))).scalars().all()) == n_total - 1


# ── Endpoint ────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_endpoint_turnos_de_contexto(db, llm, monkeypatch):
    from httpx import ASGITransport, AsyncClient
    from app.main import app
    from test_project_isolation import _cabeceras, _token
    import app.routers.agents as agents_router

    user, proyecto, art = await _articulo()

    async def sin_rag(*a, **k):
        return ["1 de 3 fuentes verificadas."]
    monkeypatch.setattr(agents_router, "_rag_notes_for_context", sin_rag)
    llm(abierto("¿Palabras clave?"), cierre(CONTEXTO_OK))

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        tok = await _token(ac, "ctx@ejemplo.com")
        h = _cabeceras(tok, proyecto.id)
        url = f"/api/v1/agents/{art.id}/context/turns"

        r = await ac.post(url, json={"message": DICHO[0]}, headers=h)
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "open" and r.json()["reply"] == "¿Palabras clave?"
        assert r.json()["context"] is None

        r = await ac.post(url, json={"message": DICHO[1] + " " + DICHO[2]}, headers=h)
        body = r.json()
        assert body["status"] == "ready" and body["context"]["keywords"] == ["aerogel", "sílice"]

        # Sin cabecera de proyecto no hay dónde aislar; mensaje vacío es 422.
        assert (await ac.post(url, json={"message": "x"},
                              headers={"Authorization": f"Bearer {tok}"})).status_code == 400
        assert (await ac.post(url, json={"message": "  ", "restart": True}, headers=h)).status_code == 422
        # Ready sin restart es conflicto.
        assert (await ac.post(url, json={"message": "otra"}, headers=h)).status_code == 409


@pytest.mark.asyncio
async def test_endpoint_llm_caido_es_503_y_articulo_ajeno_403(db, llm, monkeypatch):
    from httpx import ASGITransport, AsyncClient
    from app.main import app
    from test_project_isolation import _cabeceras, _token, _usuario
    import app.routers.agents as agents_router

    user, proyecto, art = await _articulo()

    async def nada(*a, **k):
        return []
    monkeypatch.setattr(agents_router, "_rag_notes_for_context", nada)
    llm(RuntimeError("caído"))
    otra = await _usuario("otra@ejemplo.com")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        url = f"/api/v1/agents/{art.id}/context/turns"
        tok = await _token(ac, "ctx@ejemplo.com")
        assert (await ac.post(url, json={"message": "hola"},
                              headers=_cabeceras(tok, proyecto.id))).status_code == 503
        tok2 = await _token(ac, otra.email)
        r = await ac.post(url, json={"message": "hola"}, headers=_cabeceras(tok2, proyecto.id))
        assert r.status_code in (403, 404)
