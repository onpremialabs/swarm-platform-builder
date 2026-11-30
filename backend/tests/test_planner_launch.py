"""SPEC-043 / T31.5 - ejecutar por `plan_id` (AC7, AC8, AC9, AC15). LLM y orquestador simulados."""
import uuid
from datetime import datetime

import pytest
from sqlalchemy import select

import app.platform.planner as planner_pkg
from test_project_isolation import (  # noqa: F401  (fixtures y ayudas de ese modulo)
    _cabeceras, _proyecto, _token, _usuario, client, db,
)
from test_published_single_gate import (  # noqa: F401
    FUENTE, IMRAD, RAPIDO, _leer, _llm_falso, _sin_red,
)
from test_review_exhausted import FLUJO, pipeline  # noqa: F401
from app.core.database import AsyncSessionLocal
from app.models import AgentPlanModel, ArticleModel, ArticleStatus, UserRole
from app.modules.agents.adapters import revisor as adapter_revisor
from app.modules.agents.application import use_cases as orquestador
from app.platform.planner import launch as plan_launch
from app.platform.planner.rag_readiness import RagReadiness


@pytest.fixture
def rag(monkeypatch):
    estado = {"ready": True}

    async def fake(session, project_id, plan, **kw):
        if estado["ready"]:
            return RagReadiness(applicable=False)
        return RagReadiness(applicable=True, unavailable=True, messages=["sin indice"],
                            actions=["Reindexa"])
    monkeypatch.setattr(planner_pkg, "check_rag_readiness", fake)
    return estado


async def _entorno(cuerpo="", secuencia=None, estado="approved", agentes=None):
    autora = await _usuario("autora@ejemplo.com", UserRole.REDACTOR)
    proyecto = await _proyecto("P", owner_id=autora.id)
    async with AsyncSessionLocal() as s:
        art = ArticleModel(title="T", body=cuerpo, author_id=autora.id, project_id=proyecto.id,
                           status=ArticleStatus.DRAFT, responsible_author_id=autora.id)
        s.add(art)
        await s.commit()
        await s.refresh(art)
    plan = await _plan(art, proyecto, secuencia or RAPIDO, estado, agentes)
    return autora, proyecto, art, plan


async def _plan(art, proyecto, secuencia, estado="approved", agentes=None):
    async with AsyncSessionLocal() as s:
        fila = AgentPlanModel(
            article_id=art.id, project_id=proyecto.id,
            plan={"agents": agentes or [{"agent": n, "reason": "r"} for n in secuencia],
                  "rationale": "x"},
            context_digest={}, validation={"ready_to_launch": True}, questions=[], edits=[],
            status=estado, created_by=art.author_id, created_at=datetime.utcnow())
        s.add(fila)
        await s.commit()
        await s.refresh(fila)
        return fila


@pytest.fixture
def lanzados(monkeypatch):
    import app.routers.agents as agents_router
    registro = []

    async def _fake(**kwargs):
        registro.append(kwargs)

    monkeypatch.setattr(agents_router.Orchestrator, "run", staticmethod(_fake))
    return registro


def _nuevo_cliente():
    from httpx import ASGITransport, AsyncClient
    from app.main import app
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _run(client, autora, proyecto, art, body, params=None, headers=True):
    async with _nuevo_cliente() as ac:
        token = await _token(ac, autora.email)
        h = _cabeceras(token, proyecto.id) if headers else {"Authorization": f"Bearer {token}"}
        return await ac.post(f"/api/v1/agents/{art.id}/run", json=body, params=params or {}, headers=h)


async def _plan_actual(plan_id):
    async with AsyncSessionLocal() as s:
        return await s.get(AgentPlanModel, plan_id)


# -- AC7: manda la secuencia del plan -----------------------------------------

@pytest.mark.asyncio
async def test_con_plan_la_secuencia_es_la_del_plan_y_la_del_cliente_se_ignora(
        db, client, rag, lanzados, caplog):
    autora, proy, art, plan = await _entorno()
    with caplog.at_level("WARNING"):
        r = await _run(client, autora, proy, art,
                       {"plan_id": str(plan.id), "flow_sequence": ["formateador", "publicador"]})
    assert r.status_code == 200, r.text
    assert r.json()["flow_sequence"] == RAPIDO
    assert len(lanzados) == 1
    k = lanzados[0]
    assert k["flow_sequence"] == RAPIDO and k["plan_id"] == plan.id
    assert "se ignora la flow_sequence del cliente" in k["launch_notes"][0]
    assert "se ignora la flow_sequence del cliente" in caplog.text
    fila = await _plan_actual(plan.id)
    e = fila.launches[-1]
    assert e["outcome"] == "launched" and e["ignored_client_sequence"] == ["formateador", "publicador"]
    assert e["sequence"] == RAPIDO and e["by"] == str(autora.id)


@pytest.mark.asyncio
async def test_con_plan_sin_flow_sequence_no_hay_aviso(db, client, rag, lanzados):
    autora, proy, art, plan = await _entorno()
    r = await _run(client, autora, proy, art, {"plan_id": str(plan.id)})
    assert r.status_code == 200, r.text
    assert lanzados[0]["launch_notes"] == []
    assert (await _plan_actual(plan.id)).launches[-1]["ignored_client_sequence"] is None


@pytest.mark.asyncio
async def test_sin_plan_id_se_mantiene_el_comportamiento_de_siempre(db, client, rag, lanzados):
    autora, proy, art, _ = await _entorno()
    r = await _run(client, autora, proy, art, {"flow_sequence": RAPIDO})
    assert r.status_code == 200, r.text
    assert lanzados[0]["plan_id"] is None and lanzados[0]["flow_sequence"] == RAPIDO
    r2 = await _run(client, autora, proy, art, {})
    assert r2.status_code == 422


@pytest.mark.asyncio
@pytest.mark.parametrize("estado", ["proposed", "superseded"])
async def test_solo_se_ejecuta_un_plan_aprobado(db, client, rag, lanzados, estado):
    autora, proy, art, plan = await _entorno(estado=estado)
    r = await _run(client, autora, proy, art, {"plan_id": str(plan.id)})
    assert r.status_code == 409 and lanzados == []


@pytest.mark.asyncio
async def test_plan_ajeno_o_sin_cabecera_de_proyecto_no_se_encuentra(db, client, rag, lanzados):
    autora, proy, art, plan = await _entorno()
    otro = await _proyecto("Otro", owner_id=autora.id)
    r = await _run(client, autora, otro, art, {"plan_id": str(plan.id)})
    assert r.status_code == 404
    r = await _run(client, autora, proy, art, {"plan_id": str(plan.id)}, headers=False)
    assert r.status_code == 404
    r = await _run(client, autora, proy, art, {"plan_id": str(uuid.uuid4())})
    assert r.status_code == 404 and lanzados == []


@pytest.mark.asyncio
async def test_el_plan_de_otro_articulo_no_se_ejecuta(db, client, rag, lanzados):
    autora, proy, art, _ = await _entorno()
    async with AsyncSessionLocal() as s:
        otro = ArticleModel(title="O", body="", author_id=autora.id, project_id=proy.id)
        s.add(otro)
        await s.commit()
        await s.refresh(otro)
    ajeno = await _plan(otro, proy, RAPIDO)
    r = await _run(client, autora, proy, art, {"plan_id": str(ajeno.id)})
    assert r.status_code == 404 and lanzados == []


# -- Heredado de T31.4: revalidar y volver a comprobar el RAG al lanzar -------

@pytest.mark.asyncio
async def test_al_lanzar_se_revalida_el_plan_y_se_niega_con_el_motivo_por_regla(
        db, client, rag, lanzados):
    # Aprobado en su dia, pero hoy un agente no esta en el catalogo.
    autora, proy, art, plan = await _entorno(secuencia=["redactor", "inventado", "publicador"])
    r = await _run(client, autora, proy, art, {"plan_id": str(plan.id)})
    assert r.status_code == 409, r.text
    d = r.json()["detail"]
    assert d["plan_id"] == str(plan.id)
    assert "unknown_agent" in {m["rule"] for m in d["reasons"]}
    assert lanzados == []
    e = (await _plan_actual(plan.id)).launches[-1]
    assert e["outcome"] == "denied" and e["reasons"]


@pytest.mark.asyncio
async def test_al_lanzar_se_vuelve_a_comprobar_el_rag(db, client, rag, lanzados):
    autora, proy, art, plan = await _entorno(secuencia=FLUJO)
    rag["ready"] = False                      # tras la aprobacion el indice dejo de cumplir
    r = await _run(client, autora, proy, art, {"plan_id": str(plan.id)})
    assert r.status_code == 409, r.text
    motivos = r.json()["detail"]["reasons"]
    assert [m["rule"] for m in motivos] == ["rag_readiness"]
    assert "sin indice" in motivos[0]["message"] and motivos[0]["actions"] == ["Reindexa"]
    assert lanzados == []
    # Reanudar continua algo ya autorizado: no se vuelve a exigir el RAG.
    r2 = await _run(client, autora, proy, art, {"plan_id": str(plan.id)}, params={"resume": "true"})
    assert r2.status_code == 200 and lanzados[0]["resume"] is True


# -- Cascada de modelos --------------------------------------------------------

@pytest.mark.asyncio
async def test_el_modelo_del_plan_es_un_ajuste_de_ejecucion_y_manda_sobre_el_cliente(
        db, client, rag, lanzados):
    autora, proy, art, plan = await _entorno(agentes=[
        {"agent": "redactor", "reason": "r", "model": "qwen2.5:7b-instruct"},
        {"agent": "revisor", "reason": "r"}, {"agent": "publicador", "reason": "r"}])
    r = await _run(client, autora, proy, art, {
        "plan_id": str(plan.id),
        "agent_settings": {"redactor": {"model": "otro:1b", "temperature": 0.2},
                           "revisor": {"model": "revisor:3b"}}})
    assert r.status_code == 200, r.text
    ajustes = lanzados[0]["agent_settings"]
    assert ajustes["redactor"]["model"] == "qwen2.5:7b-instruct"
    assert ajustes["redactor"]["temperature"] == 0.2
    assert ajustes["revisor"]["model"] == "revisor:3b"      # el plan no fija modelo aqui


def test_el_modelo_del_plan_no_se_salta_la_cascada(monkeypatch):
    from app.core.config import settings
    from app.platform.llm import resolve_agent_model

    monkeypatch.setattr(settings, "LLM_PROVIDER", "ollama")
    ajustes = {}
    plan_launch.apply_plan_models(ajustes, {"redactor": "qwen2.5:7b-instruct"})
    assert resolve_agent_model("redactor", ajustes) == "qwen2.5:7b-instruct"
    # Un modelo de otro proveedor no secuestra el despliegue: sigue el resto de la cascada.
    ajustes = {}
    plan_launch.apply_plan_models(ajustes, {"redactor": "claude-sonnet-4-5"})
    assert resolve_agent_model("redactor", ajustes) != "claude-sonnet-4-5"
    assert resolve_agent_model("redactor", ajustes) == resolve_agent_model("redactor", {})


# -- AC8: ejecucion ininterrumpida ---------------------------------------------

async def _correr(art, autora, *, plan_id, resume=False):
    return await orquestador.Orchestrator.run(
        article_id=art.id, author_id=autora.id, title="T", keywords=[],
        scientific_format="apa", flow_sequence=FLUJO, plan_id=plan_id, resume=resume)


@pytest.mark.asyncio
async def test_por_plan_no_se_abre_ninguna_pausa_y_agotadas_las_vueltas_pide_revision_humana(
        db, pipeline, monkeypatch):
    llamados, eventos = pipeline
    canales = []

    async def revisor(state):
        llamados.append("revisor")
        canales.append(state.get("_request_decision"))
        return {"approval_score": 55, "coherent": False, "review_status": "ok", "feedback": ["f"],
                "loop_count": (state.get("loop_count") or 0) + 1, "user_decision": None}

    monkeypatch.setattr(adapter_revisor, "run_revisor", revisor)
    autora, proy, art, plan = await _entorno(secuencia=FLUJO)
    await _correr(art, autora, plan_id=plan.id)
    assert canales == [None, None, None]                    # sin canal: nada que pausar
    assert not any(e["type"] == "await_decision" for e in eventos)
    assert llamados.count("revisor") == 3 and "publicador" not in llamados
    async with AsyncSessionLocal() as s:
        a = (await s.execute(select(ArticleModel).where(ArticleModel.id == art.id))).scalars().first()
    assert a.status == ArticleStatus.REQUIRES_HUMAN_REVIEW

    # Sin plan, el canal de decision existe como siempre.
    canales.clear()
    await _correr(art, autora, plan_id=None)
    assert all(callable(c) for c in canales) and len(canales) == 3


def test_el_revisor_real_sin_canal_sigue_el_bucle_sin_preguntar(monkeypatch):
    import asyncio

    async def llm(*a, **k):
        return '{"approval_score": 45, "coherent": false, "feedback": ["falta rigor"]}'

    monkeypatch.setattr(adapter_revisor, "call_llm", llm)
    out = asyncio.run(adapter_revisor.run_revisor(
        {"draft_text": "x", "loop_count": 0, "agent_settings": {}, "unattended": True}))
    assert out["user_decision"] is None and out["hitl"]["origin"] == "no_channel"


@pytest.mark.asyncio
async def test_un_fallo_detiene_con_error_y_motivo_y_se_reanuda(db, pipeline, monkeypatch):
    llamados, eventos = pipeline
    estado = {"falla": True}

    async def formateador(state):
        llamados.append("formateador")
        if estado["falla"]:
            raise RuntimeError("el formateador cayo")
        return {"formatted_text": "x"}

    async def revisor(state):
        llamados.append("revisor")
        return {"approval_score": 95, "coherent": True, "review_status": "ok", "feedback": [],
                "loop_count": 0, "user_decision": None}

    from app.modules.agents.adapters import formateador as adapter_formateador
    monkeypatch.setattr(adapter_revisor, "run_revisor", revisor)
    monkeypatch.setattr(adapter_formateador, "run_formateador", formateador)
    autora, proy, art, plan = await _entorno(secuencia=FLUJO)
    with pytest.raises(Exception, match="el formateador cayo"):
        await _correr(art, autora, plan_id=plan.id)
    fin = next(e for e in eventos if e["type"] == "done_error")
    assert "el formateador cayo" in fin["error"] and fin["can_resume"] is True
    estado["falla"] = False
    await _correr(art, autora, plan_id=plan.id, resume=True)
    assert llamados.count("redactor") == 1 and "publicador" in llamados   # no rehizo lo hecho


@pytest.mark.asyncio
async def test_la_ejecucion_se_liga_al_plan_en_agent_runs(db, pipeline, monkeypatch):
    payloads = []

    async def _start(agent_name, article_id, author_id, input_payload):
        payloads.append(input_payload)
        return uuid.uuid4()

    monkeypatch.setattr(orquestador, "log_run_start", _start)
    autora, proy, art, plan = await _entorno(secuencia=FLUJO)
    await _correr(art, autora, plan_id=plan.id)
    assert payloads and all(p["plan_id"] == str(plan.id) for p in payloads)
    payloads.clear()
    await _correr(art, autora, plan_id=None)
    assert payloads and all("plan_id" not in p for p in payloads)


PARIDAD: dict = {}


@pytest.mark.asyncio
@pytest.mark.parametrize("modo", ["adapters", "capabilities"])
async def test_por_plan_ambos_motores_dan_el_mismo_estado(db, pipeline, monkeypatch, modo):
    from app.core.config import settings as ajustes
    monkeypatch.setattr(ajustes, "AGENT_ENGINE", modo, raising=False)

    async def revisor(state):
        return {"approval_score": 95, "coherent": True, "review_status": "ok", "feedback": [],
                "loop_count": 0, "user_decision": None}

    monkeypatch.setattr(adapter_revisor, "run_revisor", revisor)
    autora, proy, art, plan = await _entorno(secuencia=FLUJO)
    final = await _correr(art, autora, plan_id=plan.id)
    comparable = {k: v for k, v in final.items()
                  if k not in {"article_id", "author_id", "plan_id"} and not k.startswith("_")}
    assert final["plan_id"] == str(plan.id) and final["unattended"] is True
    PARIDAD[modo] = comparable
    if len(PARIDAD) == 2:
        assert PARIDAD["adapters"] == PARIDAD["capabilities"]
        PARIDAD.clear()


# -- AC9 y AC15: del plan a la aprobacion humana de la publicacion ------------

@pytest.mark.asyncio
async def test_plan_aprobado_deja_in_review_con_informe_y_solo_otra_persona_publica(
        db, client, rag, monkeypatch, _sin_red):
    from app.modules.agents.adapters import publicador

    aplicar = publicador._apply_gate

    async def con_fuentes(session, article, state, log):
        return await aplicar(session, article, {**state, "sources": [FUENTE]}, log)

    monkeypatch.setattr(publicador, "_apply_gate", con_fuentes)
    _llm_falso(monkeypatch, IMRAD)
    autora, proy, art, plan = await _entorno()
    revisora = await _usuario("revisora@ejemplo.com", UserRole.REDACTOR)

    r = await _run(client, autora, proy, art, {"plan_id": str(plan.id)})
    assert r.status_code == 200, r.text            # el pipeline corre en la tarea de fondo

    tras, informes = await _leer(art.id)
    assert tras.status == ArticleStatus.IN_REVIEW and len(informes) >= 1
    assert tras.published_at is None and tras.approved_by is None   # aprobar el plan no publica
    assert (await _plan_actual(plan.id)).status == "approved"

    from httpx import ASGITransport, AsyncClient
    from app.main import app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        ta = await _token(ac, autora.email)
        ha = _cabeceras(ta, proy.id)
        # Quien lanzo el pipeline no aprueba su propio articulo.
        assert (await ac.post(f"/api/v1/articles/{art.id}/approve", headers=ha)).status_code == 403
        # Puede designar a una persona revisora; esa si aprueba.
        a = await ac.post(f"/api/v1/articles/{art.id}/assign-reviewer", headers=ha,
                          json={"reviewer_identifier": revisora.email})
        assert a.status_code == 200, a.text
        tr = await _token(ac, revisora.email)
        ok = await ac.post(f"/api/v1/articles/{art.id}/approve", headers=_cabeceras(tr, proy.id))
        assert ok.status_code == 200, ok.text
    final, _ = await _leer(art.id)
    assert final.status == ArticleStatus.PUBLISHED and final.approved_by == revisora.id


@pytest.mark.asyncio
async def test_la_traza_del_plan_recoge_los_lanzamientos(db, client, rag, lanzados):
    autora, proy, art, plan = await _entorno()
    await _run(client, autora, proy, art, {"plan_id": str(plan.id), "flow_sequence": ["publicador"]})
    async with _nuevo_cliente() as ac:
        token = await _token(ac, autora.email)
        r = await ac.get(f"/api/v1/agents/{art.id}/plan/explain", headers=_cabeceras(token, proy.id))
    lanz = [s for s in r.json()["steps"] if s["step"] == "launch"]
    assert len(lanz) == 1 and lanz[0]["ignored_client_sequence"] == ["publicador"]
    assert lanz[0]["output"]["sequence"] == RAPIDO and lanz[0]["outcome"] == "launched"
