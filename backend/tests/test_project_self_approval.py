"""SPEC-032 AC18 / T20.17 — autoaprobación por proyecto (ADR-0013)."""
import dataclasses

import pytest
from sqlalchemy import select

from test_approval import (  # noqa: F401  (escenario y fixtures)
    CUERPO, _aprobar, _articulo, _escenario, client, db,
)
from test_project_isolation import _cabeceras, _token
from app.core.database import AsyncSessionLocal
from app.models import ArticleModel, ArticleStatus
from app.models.audit_log import AuditLogModel
from app.modules.agents.domain import pipeline_templates
from app.platform.projects import loader
from app.platform.publication_gate.approval_config import (
    ApprovalConfig, ApprovalConfigError, parse_approval,
)


def _con_autoaprobacion(monkeypatch, valor=True):
    real = pipeline_templates.package

    def falso(slug=None):
        return dataclasses.replace(real(slug), approval=ApprovalConfig(allow_self_approval=valor))

    monkeypatch.setattr(pipeline_templates, "package", falso)


async def _propietaria_revisora(art, autora):
    async with AsyncSessionLocal() as s:
        a = await _articulo(art.id)
        a.reviewer_id = autora.id
        s.add(a)
        await s.commit()


# ── Validación al cargar la plantilla ───────────────────────────────────────

def test_por_defecto_es_false():
    assert parse_approval(None) == ApprovalConfig(False)
    assert parse_approval({}) == ApprovalConfig(False)
    assert parse_approval({"allow_self_approval": True}).allow_self_approval is True


@pytest.mark.parametrize("crudo", [
    {"allow_self_approval": "false"}, {"allow_self_approval": 1}, {"allow_self_approval": None},
    {"allow_self_aprobal": True}, [True], "si",
])
def test_valores_rotos_fallan_al_cargar(crudo):
    with pytest.raises(ApprovalConfigError):
        parse_approval(crudo)


def test_la_plantilla_con_un_valor_roto_no_carga():
    with pytest.raises(loader.TemplateError, match="allow_self_approval"):
        loader._aprobacion({"approval": {"allow_self_approval": "true"}})


def test_las_plantillas_actuales_no_autoaprueban():
    for slug in ("publicaciones", "paper-cientifico"):
        assert loader.load(slug).approval.allow_self_approval is False


# ── Comportamiento ──────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_sin_declaracion_rige_el_403(db, client):
    autora, _, proyecto, art = await _escenario()
    await _propietaria_revisora(art, autora)
    assert (await _aprobar(client, autora, proyecto, art)).status_code == 403
    a = await _articulo(art.id)
    assert a.status == ArticleStatus.IN_REVIEW and a.self_approved is False


@pytest.mark.asyncio
async def test_con_declaracion_el_propietario_aprueba_y_queda_registrado(db, client, monkeypatch):
    _con_autoaprobacion(monkeypatch)
    autora, _, proyecto, art = await _escenario()
    await _propietaria_revisora(art, autora)
    r = await _aprobar(client, autora, proyecto, art)
    assert r.status_code == 200, r.text
    a = await _articulo(art.id)
    assert a.status == ArticleStatus.PUBLISHED and a.self_approved is True
    assert a.approved_by == autora.id and a.approved_text_sha256
    async with AsyncSessionLocal() as s:
        fila = (await s.execute(select(AuditLogModel).where(AuditLogModel.action == "article.approved"))).scalars().first()
    assert fila.detail["self_approved"] is True


@pytest.mark.asyncio
async def test_el_informe_dice_sin_revision_independiente(db, client, monkeypatch):
    _con_autoaprobacion(monkeypatch)
    from httpx import ASGITransport, AsyncClient
    from app.main import app

    autora, _, proyecto, art = await _escenario()
    await _propietaria_revisora(art, autora)
    assert (await _aprobar(client, autora, proyecto, art)).status_code == 200
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        token = await _token(ac, autora.email)
        r = await ac.get(f"/api/v1/articles/{art.id}/gate-report", headers=_cabeceras(token, proyecto.id))
    assert r.status_code == 200
    assert r.json()["self_approved"] is True
    assert "sin revisión independiente" in r.json()["notice"]


@pytest.mark.asyncio
async def test_aprobacion_de_otra_persona_no_es_self_approved(db, client, monkeypatch):
    _con_autoaprobacion(monkeypatch)
    _, revisora, proyecto, art = await _escenario()
    assert (await _aprobar(client, revisora, proyecto, art)).status_code == 200
    assert (await _articulo(art.id)).self_approved is False


@pytest.mark.asyncio
@pytest.mark.parametrize("escenario,codigo", [
    ({"informe": "viejo"}, "text_changed"),
    ({"informe": "bloqueado"}, "gate_blockers"),
    ({"responsable": False}, "no_responsible_author"),
    ({"informe": None}, "no_gate_report"),
])
async def test_con_declaracion_no_se_relaja_nada_mas(db, client, monkeypatch, escenario, codigo):
    _con_autoaprobacion(monkeypatch)
    autora, _, proyecto, art = await _escenario(**escenario)
    await _propietaria_revisora(art, autora)
    r = await _aprobar(client, autora, proyecto, art)
    assert r.status_code == 409 and r.json()["detail"]["code"] == codigo
    assert (await _articulo(art.id)).status == ArticleStatus.IN_REVIEW


@pytest.mark.asyncio
async def test_con_declaracion_un_tercero_ajeno_sigue_con_403(db, client, monkeypatch):
    from test_project_isolation import _usuario
    from app.models import UserRole

    _con_autoaprobacion(monkeypatch)
    _, _, proyecto, art = await _escenario()
    otra = await _usuario("otra@ejemplo.com", UserRole.REDACTOR)
    assert (await _aprobar(client, otra, proyecto, art)).status_code in (403, 404)
    assert (await _articulo(art.id)).status == ArticleStatus.IN_REVIEW
