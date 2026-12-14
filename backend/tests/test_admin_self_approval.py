"""#757 — `approval.admin_self_approval`: el admin aprueba lo que lanzó; el resto de roles, no."""
import dataclasses

import pytest

from test_approval import (  # noqa: F401  (fixtures y escenario)
    CUERPO, REVISION_OK, _aprobar, _articulo, client, db,
)
from test_project_isolation import _cabeceras, _proyecto, _token, _usuario
from app.core.database import AsyncSessionLocal
from app.models import ArticleModel, ArticleStatus, PublicationGateReportModel, UserRole
from app.modules.agents.domain import pipeline_templates
from app.platform.projects import loader
from app.platform.publication_gate.approval_config import (
    ApprovalConfig, ApprovalConfigError, parse_approval,
)
from app.platform.publication_gate.service import text_sha256


def _opcion(monkeypatch, valor):
    real = pipeline_templates.package

    def falso(slug=None):
        return dataclasses.replace(real(slug), approval=ApprovalConfig(admin_self_approval=valor))

    monkeypatch.setattr(pipeline_templates, "package", falso)


async def _autor(rol, informe="vigente"):
    """Usuaria con `rol` que es propietaria del artículo y su revisora asignada."""
    u = await _usuario(f"{rol.value}@ejemplo.com", rol)
    proyecto = await _proyecto("P", owner_id=u.id)
    async with AsyncSessionLocal() as s:
        art = ArticleModel(title="T", body=CUERPO, author_id=u.id, project_id=proyecto.id,
                           status=ArticleStatus.IN_REVIEW, reviewer_id=u.id,
                           responsible_author_id=u.id)
        s.add(art)
        await s.commit()
        await s.refresh(art)
        if informe:
            s.add(PublicationGateReportModel(
                article_id=art.id,
                text_sha256=text_sha256(CUERPO if informe != "viejo" else "otro texto"),
                criteria={"passed": informe != "bloqueado", "criteria": [], "review": REVISION_OK},
                sources=[]))
            await s.commit()
    return u, proyecto, art


async def _post(client, usuario, proyecto, art, camino):
    from httpx import ASGITransport, AsyncClient
    from app.main import app

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        token = await _token(ac, usuario.email)
        return await ac.post(f"/api/v1/articles/{art.id}/{camino}", headers=_cabeceras(token, proyecto.id))


# ── Validación al cargar la plantilla ───────────────────────────────────────

def test_por_defecto_es_false():
    assert parse_approval(None).admin_self_approval is False
    assert parse_approval({}).admin_self_approval is False
    assert parse_approval({"admin_self_approval": True}).admin_self_approval is True


@pytest.mark.parametrize("valor", ["true", "false", 1, None, [True]])
def test_valor_no_booleano_es_error(valor):
    with pytest.raises(ApprovalConfigError):
        parse_approval({"admin_self_approval": valor})


def test_la_plantilla_con_valor_roto_no_carga():
    with pytest.raises(loader.TemplateError, match="admin_self_approval"):
        loader._aprobacion({"approval": {"admin_self_approval": "true"}})


def test_solo_paper_cientifico_lo_activa():
    assert loader.load("paper-cientifico").approval.admin_self_approval is True
    assert loader.load("publicaciones").approval.admin_self_approval is False
    assert loader.load("paper-cientifico").approval.allow_self_approval is False


# ── Las cuatro combinaciones ────────────────────────────────────────────────

@pytest.mark.asyncio
@pytest.mark.parametrize("camino", ["approve", "publish"])
async def test_admin_autor_con_la_opcion_pasa(db, client, monkeypatch, camino):
    _opcion(monkeypatch, True)
    admin, proyecto, art = await _autor(UserRole.ADMIN)
    r = await _post(client, admin, proyecto, art, camino)
    assert r.status_code == 200, r.text
    a = await _articulo(art.id)
    assert a.status == ArticleStatus.PUBLISHED and a.self_approved is True


@pytest.mark.asyncio
@pytest.mark.parametrize("camino", ["approve", "publish"])
@pytest.mark.parametrize("informe,codigo", [("viejo", "text_changed"), ("bloqueado", "gate_blockers")])
async def test_admin_autor_con_la_opcion_sigue_sujeto_a_la_compuerta(db, client, monkeypatch, camino, informe, codigo):
    _opcion(monkeypatch, True)
    admin, proyecto, art = await _autor(UserRole.ADMIN, informe=informe)
    r = await _post(client, admin, proyecto, art, camino)
    assert r.status_code == 409, r.text
    assert (await _articulo(art.id)).status != ArticleStatus.PUBLISHED


@pytest.mark.asyncio
@pytest.mark.parametrize("camino", ["approve", "publish"])
async def test_redactor_autor_y_revisor_asignado_siguen_con_403(db, client, monkeypatch, camino):
    _opcion(monkeypatch, True)
    redactor, proyecto, art = await _autor(UserRole.REDACTOR)  # además es el revisor asignado
    r = await _post(client, redactor, proyecto, art, camino)
    assert r.status_code == 403
    a = await _articulo(art.id)
    assert a.status == ArticleStatus.IN_REVIEW and a.self_approved is False


@pytest.mark.asyncio
@pytest.mark.parametrize("camino", ["approve", "publish"])
async def test_admin_autor_sin_la_opcion_recibe_403(db, client, monkeypatch, camino):
    _opcion(monkeypatch, False)
    admin, proyecto, art = await _autor(UserRole.ADMIN)
    r = await _post(client, admin, proyecto, art, camino)
    assert r.status_code == 403
    assert (await _articulo(art.id)).status == ArticleStatus.IN_REVIEW


def test_approval_denial_distingue_el_rol():
    from types import SimpleNamespace as N
    from app.platform.publication_gate.approval import approval_denial

    art = N(author_id=1, reviewer_id=1, responsible_author_id=1, body=CUERPO)
    kw = dict(article=art, user_id=1, report=None, enforce=False, allow_self_approval=False)
    assert approval_denial(role="admin", admin_self_approval=True, **kw)[0] is None
    assert approval_denial(role="redactor", admin_self_approval=True, **kw)[0].code == "owner_cannot_approve"
    assert approval_denial(role="admin", admin_self_approval=False, **kw)[0].code == "owner_cannot_approve"
