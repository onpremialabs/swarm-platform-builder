"""SPEC-043 / T31.4 — persistencia del plan, edición, aprobación y traza (AC10, AC15). LLM simulado."""
import json
import os
import sys
from pathlib import Path

import pytest
import pytest_asyncio
from sqlalchemy import select

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))

TEST_DB_PATH = (ROOT_DIR / "tests" / "test_planner_plans.db").resolve()
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{TEST_DB_PATH.as_posix()}"
os.environ.setdefault("DEBUG", "true")
os.environ.setdefault("SECRET_KEY", "ci-secret-not-for-prod")

from httpx import ASGITransport, AsyncClient  # noqa: E402

import app.platform.planner as planner_pkg  # noqa: E402
from app.core.database import AsyncSessionLocal, Base, engine  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.models import (  # noqa: E402
    AgentPlanModel, AgentRunStepModel, ArticleModel, ProjectModel, UserModel, UserRole,
)
from app.platform.planner import plans, propose as propose_mod  # noqa: E402
from app.platform.planner.rag_readiness import RagReadiness  # noqa: E402

COMPLETO = ["investigador", "redactor", "revisor", "formateador", "publicador"]
CONTEXTO = {
    "focus": "aislamiento térmico; contacto ana@ejemplo.com o +34 600 123 456",
    "keywords": ["aerogel", "sílice"],
    "scientific_format": "apa",
}


def plan_llm(nombres):
    async def fake(prompt, **kw):
        return json.dumps({"agents": [{"name": n, "reason": f"porque {n}"} for n in nombres],
                           "rationale": "resumen"})
    return fake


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


@pytest.fixture
def rag(monkeypatch):
    estado = {"ready": True}

    async def fake(session, project_id, plan, **kw):
        if estado["ready"]:
            return RagReadiness(applicable=False)
        return RagReadiness(applicable=True, unavailable=True, messages=["sin índice"])
    monkeypatch.setattr(planner_pkg, "check_rag_readiness", fake)
    return estado


async def _usuario(email, role=UserRole.REDACTOR):
    async with AsyncSessionLocal() as s:
        u = UserModel(email=email, hashed_password=hash_password("Contrasena-1234"),
                      full_name=email.split("@")[0], role=role, is_active=True)
        s.add(u)
        await s.commit()
        await s.refresh(u)
        return u


async def _entorno():
    autor = await _usuario("autor@ejemplo.com")
    async with AsyncSessionLocal() as s:
        p = ProjectModel(name="P", description="", owner_id=autor.id, is_system=True)
        s.add(p)
        await s.commit()
        await s.refresh(p)
        a = ArticleModel(title="Aerogeles", body="", author_id=autor.id, project_id=p.id)
        s.add(a)
        await s.commit()
        await s.refresh(a)
    return autor, p, a


async def _headers(ac, email, project):
    r = await ac.post("/api/v1/auth/login", json={"email": email, "password": "Contrasena-1234"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}", "X-Project-Id": str(project.id)}


async def _proponer(ac, h, article, monkeypatch, nombres=COMPLETO, **body):
    monkeypatch.setattr(propose_mod, "call_llm", plan_llm(nombres))
    return await ac.post(f"/api/v1/agents/{article.id}/plan", headers=h,
                         json={"context": CONTEXTO, "answers": {"¿Audiencia?": "mi madre Ana, 600 123 456"}, **body})


@pytest.mark.asyncio
async def test_proponer_persiste_traza_sin_datos_personales_y_no_ejecuta(db, client, rag, monkeypatch):
    autor, p, a = await _entorno()
    async with client as ac:
        h = await _headers(ac, autor.email, p)
        r = await _proponer(ac, h, a, monkeypatch)
    assert r.status_code == 201, r.text
    d = r.json()
    assert d["status"] == "proposed" and d["ready_to_launch"] is True
    assert [x["agent"] for x in d["plan"]["agents"]] == COMPLETO
    assert d["model"]
    digest = json.dumps(d["context_digest"], ensure_ascii=False)
    assert "ana@" not in digest and "600 123" not in digest
    assert "[correo]" in digest and "[teléfono]" in digest
    assert "mi madre" not in digest                       # las respuestas literales no se guardan
    assert d["questions"] == ["¿Audiencia?"]
    reglas = {x["rule"]: x["passed"] for x in d["validation"]["rules"]}
    assert reglas["must_end_with_closing_agent"] and reglas["unknown_agent"]
    async with AsyncSessionLocal() as s:
        assert (await s.execute(select(AgentRunStepModel))).scalars().all() == []


@pytest.mark.asyncio
async def test_editar_revalida_y_deja_diff_quien_y_cuando(db, client, rag, monkeypatch):
    autor, p, a = await _entorno()
    async with client as ac:
        h = await _headers(ac, autor.email, p)
        base = (await _proponer(ac, h, a, monkeypatch)).json()
        # Quitar el revisor y fijar modelo del redactor: sigue siendo válido.
        agentes = [{"agent": n} for n in COMPLETO if n != "revisor"]
        agentes[1]["model"] = "qwen2.5:7b-instruct"
        r = await ac.put(f"/api/v1/agents/{a.id}/plan/{base['id']}", headers=h, json={"agents": agentes})
        assert r.status_code == 200, r.text
        nuevo = r.json()
        assert nuevo["id"] != base["id"] and nuevo["status"] == "proposed"
        assert nuevo["plan"]["agents"][1]["model"] == "qwen2.5:7b-instruct"
        e = nuevo["edits"][-1]
        assert e["by"] == str(autor.id) and e["at"] and e["from_plan_id"] == base["id"]
        assert e["diff"]["removed"] == ["revisor"]
        assert e["diff"]["model_changes"] == [
            {"agent": "redactor", "from": None, "to": "qwen2.5:7b-instruct"}]
        # El anterior quedó superseded.
        ant = await ac.get(f"/api/v1/agents/{a.id}/plan/explain", headers=h)
        estados = {x["id"]: x["status"] for x in ant.json()["plans"]}
        assert estados[base["id"]] == "superseded" and estados[nuevo["id"]] == "proposed"
        # Editar uno ya reemplazado: 409.
        r2 = await ac.put(f"/api/v1/agents/{a.id}/plan/{base['id']}", headers=h, json={"agents": agentes})
        assert r2.status_code == 409
        # Plan inválido (sin cierre): se guarda con sus motivos y no se aprueba.
        r3 = await ac.put(f"/api/v1/agents/{a.id}/plan/{nuevo['id']}", headers=h,
                          json={"agents": [{"agent": "investigador"}, {"agent": "redactor"}]})
        inv = r3.json()
        assert r3.status_code == 200 and inv["ready_to_launch"] is False
        assert {x["rule"]: x["passed"] for x in inv["validation"]["rules"]}["must_end_with_closing_agent"] is False
        ap = await ac.post(f"/api/v1/agents/{a.id}/plan/{inv['id']}/approve", headers=h)
        assert ap.status_code == 409
        # Agente fuera del catálogo: revalidación lo rechaza como regla, no se ejecuta.
        r4 = await ac.put(f"/api/v1/agents/{a.id}/plan/{inv['id']}", headers=h,
                          json={"agents": [{"agent": "inventado"}, {"agent": "publicador"}]})
        assert {x["rule"]: x["passed"] for x in r4.json()["validation"]["rules"]}["unknown_agent"] is False
        # Una edición que no cambia nada se rechaza.
        r5 = await ac.put(f"/api/v1/agents/{a.id}/plan/{r4.json()['id']}", headers=h,
                          json={"agents": [{"agent": "inventado"}, {"agent": "publicador"}]})
        assert r5.status_code == 422


@pytest.mark.asyncio
async def test_aprobar_solo_autor_o_admin_y_guarda_quien_y_cuando(db, client, rag, monkeypatch):
    autor, p, a = await _entorno()
    otro = await _usuario("otro@ejemplo.com")
    lector = await _usuario("lector@ejemplo.com", UserRole.LECTOR)
    admin = await _usuario("admin@ejemplo.com", UserRole.ADMIN)
    async with client as ac:
        h = await _headers(ac, autor.email, p)
        base = (await _proponer(ac, h, a, monkeypatch)).json()
        url = f"/api/v1/agents/{a.id}/plan/{base['id']}/approve"
        ho = await _headers(ac, otro.email, p)
        assert (await ac.post(url, headers=ho)).status_code == 403
        hl = await _headers(ac, lector.email, p)
        assert (await ac.post(url, headers=hl)).status_code in (403, 404)
        async with AsyncSessionLocal() as s:
            fila = await s.get(AgentPlanModel, __import__("uuid").UUID(base["id"]))
            assert fila.status == "proposed" and fila.approved_by is None
        ok = await ac.post(url, headers=h)
        assert ok.status_code == 200, ok.text
        d = ok.json()
        assert d["status"] == "approved" and d["approved_by"] == str(autor.id) and d["approved_at"]
        # Un plan ya aprobado no se vuelve a aprobar ni a editar.
        assert (await ac.post(url, headers=h)).status_code == 409
        assert (await ac.put(f"/api/v1/agents/{a.id}/plan/{base['id']}", headers=h,
                             json={"agents": [{"agent": "publicador"}]})).status_code == 409
        # La administración con rol explícito sí aprueba (otro plan del mismo artículo).
        n2 = (await _proponer(ac, h, a, monkeypatch)).json()
        ha = await _headers(ac, admin.email, p)
        r = await ac.post(f"/api/v1/agents/{a.id}/plan/{n2['id']}/approve", headers=ha)
        assert r.status_code == 200 and r.json()["approved_by"] == str(admin.id)


@pytest.mark.asyncio
async def test_sin_evidencia_en_rag_no_se_aprueba(db, client, rag, monkeypatch):
    rag["ready"] = False
    autor, p, a = await _entorno()
    async with client as ac:
        h = await _headers(ac, autor.email, p)
        d = (await _proponer(ac, h, a, monkeypatch)).json()
        assert d["ready_to_launch"] is False and d["validation"]["rag"]["ready"] is False
        r = await ac.post(f"/api/v1/agents/{a.id}/plan/{d['id']}/approve", headers=h)
        assert r.status_code == 409


@pytest.mark.asyncio
async def test_traza_se_lee_en_orden_propuesta_edicion_aprobacion(db, client, rag, monkeypatch):
    autor, p, a = await _entorno()
    async with client as ac:
        h = await _headers(ac, autor.email, p)
        base = (await _proponer(ac, h, a, monkeypatch)).json()
        e = (await ac.put(f"/api/v1/agents/{a.id}/plan/{base['id']}", headers=h,
                          json={"agents": [{"agent": n} for n in COMPLETO if n != "formateador"]})).json()
        await ac.post(f"/api/v1/agents/{a.id}/plan/{e['id']}/approve", headers=h)
        t = (await ac.get(f"/api/v1/agents/{a.id}/plan/explain", headers=h)).json()
        assert t["available"] is True
        assert [s["step"] for s in t["steps"]] == ["proposal", "edit", "approval"]
        prop, edit, apro = t["steps"]
        assert prop["model"] and prop["decision"]["rules"] and prop["input_digest"]["keywords"]
        assert edit["diff"]["removed"] == ["formateador"] and edit["by"] == str(autor.id)
        assert apro["by"] == str(autor.id)
        vigente = await ac.get(f"/api/v1/agents/{a.id}/plan", headers=h)
        assert vigente.json()["id"] == e["id"] and vigente.json()["status"] == "approved"


@pytest.mark.asyncio
async def test_sin_plan_valido_falla_cerrado_y_no_persiste(db, client, rag, monkeypatch):
    autor, p, a = await _entorno()
    async with client as ac:
        h = await _headers(ac, autor.email, p)
        r = await _proponer(ac, h, a, monkeypatch, nombres=["redactor"])  # no cierra: inválido dos veces
        assert r.status_code == 422 and r.json()["detail"]["valid"] is False
        assert (await ac.get(f"/api/v1/agents/{a.id}/plan", headers=h)).status_code == 404


@pytest.mark.asyncio
async def test_exige_proyecto_y_autoria(db, client, rag, monkeypatch):
    autor, p, a = await _entorno()
    async with client as ac:
        h = await _headers(ac, autor.email, p)
        sin_proyecto = {"Authorization": h["Authorization"]}
        r = await ac.post(f"/api/v1/agents/{a.id}/plan", headers=sin_proyecto, json={})
        assert r.status_code in (400, 422)


def test_diff_detecta_reorden():
    antes = {"agents": [{"agent": "a"}, {"agent": "b"}]}
    despues = {"agents": [{"agent": "b"}, {"agent": "a"}]}
    d = plans.diff_plans(antes, despues)
    assert d["reordered"] is True and not d["added"] and not d["removed"]
