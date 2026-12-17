"""API del brief y del log de resultados (SPEC-033 / T21.3: AC1, AC3)."""
import hashlib
import json

import pytest
from sqlalchemy import select

from test_paper_type_run import BRIEF, _entorno, _leer, _run  # noqa: F401
from test_planner_launch import _nuevo_cliente, lanzados, rag  # noqa: F401
from test_project_isolation import _cabeceras, _proyecto, _token, _usuario, db  # noqa: F401
from app.core.database import AsyncSessionLocal
from app.models import ArticleResultsItemModel, ArticleStatus, ProjectUseCaseType, UserRole
from app.models.results_item import content_sha256
from app.platform import results_log, study_brief
from app.platform.projects.loader import load

GUIAS = load("paper-cientifico").reporting_guides


async def _llamar(autora, proy, art, metodo, ruta, proyecto_header=None, **kw):
    async with _nuevo_cliente() as ac:
        token = await _token(ac, autora.email)
        return await ac.request(metodo, f"/api/v1/articles/{art.id}{ruta}",
                                headers=_cabeceras(token, proyecto_header or proy.id), **kw)


def _subir(autora, proy, art, nombre, contenido, **kw):
    return _llamar(autora, proy, art, "POST", "/results",
                   files={"file": (nombre, contenido, "application/octet-stream")}, **kw)


# --- ficha -----------------------------------------------------------------

@pytest.mark.asyncio
async def test_la_ficha_se_guarda_con_los_items_de_su_guia(db):
    autora, proy, art = await _entorno(study_brief=None)
    r = await _llamar(autora, proy, art, "PUT", "/brief", json={**BRIEF, "hypothesis": "H"})
    assert r.status_code == 200, r.text
    ficha = (await _leer(art)).study_brief
    assert ficha["study_type"] == "rct" and ficha["hypothesis"] == "H"
    assert ficha["guide_items"] and all(i.startswith("consort:") for i in ficha["guide_items"])
    g = await _llamar(autora, proy, art, "GET", "")
    assert g.json()["study_brief"]["question"] == BRIEF["question"]


@pytest.mark.asyncio
@pytest.mark.parametrize("cambio,codigo", [
    ({"question": ""}, "brief_question_required"),
    ({"question": None}, "brief_question_required"),
    ({"study_type": None}, "brief_study_type_required"),
    ({"reporting_guide": None}, "brief_reporting_guide_required"),
    ({"study_type": "inventado"}, "brief_study_type_unknown"),
    ({"reporting_guide": "inventada"}, "brief_guide_unknown"),
    ({"reporting_guide": "strobe"}, "brief_guide_not_applicable"),
    ({"question": "x" * 1001}, "brief_question_too_long"),
])
async def test_ficha_invalida_da_422_con_codigo_estable(db, cambio, codigo):
    autora, proy, art = await _entorno(study_brief=None)
    r = await _llamar(autora, proy, art, "PUT", "/brief", json={**BRIEF, **cambio})
    assert r.status_code == 422 and r.json()["detail"]["code"] == codigo, r.text
    assert (await _leer(art)).study_brief is None


@pytest.mark.asyncio
async def test_campo_desconocido_en_la_ficha_se_rechaza(db):
    autora, proy, art = await _entorno(study_brief=None)
    r = await _llamar(autora, proy, art, "PUT", "/brief", json={**BRIEF, "guide_items": ["x"]})
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_catalogo_del_proyecto_y_proyecto_sin_catalogo(db):
    autora, proy, art = await _entorno()
    async with _nuevo_cliente() as ac:
        h = _cabeceras(await _token(ac, autora.email), proy.id)
        c = (await ac.get("/api/v1/articles/brief/catalog", headers=h)).json()
    assert c["enabled"] and "rct" in [t["id"] for t in c["study_types"]]


@pytest.mark.asyncio
async def test_proyecto_sin_catalogo_no_admite_ficha(db):
    autora, proy, art = await _entorno(ProjectUseCaseType.PUBLICACIONES, study_brief=None)
    r = await _llamar(autora, proy, art, "PUT", "/brief", json=BRIEF)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "brief_unsupported"


@pytest.mark.asyncio
async def test_sin_ficha_no_se_lanza_y_con_ficha_si(db, lanzados, rag):
    autora, proy, art = await _entorno(study_brief=None)
    r = await _run(autora, proy, art)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "brief_required"
    assert (await _llamar(autora, proy, art, "PUT", "/brief", json=BRIEF)).status_code == 200
    assert (await _run(autora, proy, art)).status_code == 200


@pytest.mark.asyncio
async def test_publicaciones_no_exige_ficha(db, lanzados, rag):
    autora, proy, art = await _entorno(ProjectUseCaseType.PUBLICACIONES, study_brief=None)
    assert (await _run(autora, proy, art)).status_code == 200


@pytest.mark.asyncio
async def test_ficha_aislamiento_permisos_y_publicado(db):
    autora, proy, art = await _entorno(study_brief=None)
    otra = await _proyecto("Otro", owner_id=autora.id)
    r = await _llamar(autora, proy, art, "PUT", "/brief", proyecto_header=otra.id, json=BRIEF)
    assert r.status_code == 404
    ajena = await _usuario("ajena@ejemplo.com", UserRole.REDACTOR)
    r = await _llamar(ajena, proy, art, "PUT", "/brief", json=BRIEF)
    assert r.status_code in (403, 404)
    assert (await _leer(art)).study_brief is None
    async with AsyncSessionLocal() as s:
        a = await s.get(type(art), art.id)
        a.status = ArticleStatus.PUBLISHED
        await s.commit()
    r = await _llamar(autora, proy, art, "PUT", "/brief", json=BRIEF)
    assert r.status_code == 409


def test_validate_y_require_for_run_sin_catalogo():
    with pytest.raises(study_brief.BriefError):
        study_brief.validate(BRIEF, ())
    study_brief.require_for_run(type("A", (), {"study_brief": None})(), ())  # no exige nada


# --- log de resultados -------------------------------------------------------

LOG_JSON = json.dumps({
    "tables": [{"name": "Exactitud", "columns": ["modelo", "acc"], "rows": [["A", 0.9], ["B", 0.8]]}],
    "metrics": [{"name": "pass@1", "value": 0.42, "unit": "%"}, {"name": "n", "value": 100}],
}).encode()


@pytest.mark.asyncio
async def test_json_asigna_ids_estables_y_huella(db):
    autora, proy, art = await _entorno()
    r = await _subir(autora, proy, art, "log.json", LOG_JSON)
    assert r.status_code == 201, r.text
    items = {i["item_key"]: i for i in r.json()["items"]}
    assert set(items) == {"T1", "M1", "M2"}
    assert items["T1"]["content_sha256"] == content_sha256(
        {"columns": ["modelo", "acc"], "rows": [["A", 0.9], ["B", 0.8]]})
    assert items["M1"]["content"] == {"value": 0.42, "unit": "%"}
    assert items["T1"]["source_sha256"] == hashlib.sha256(LOG_JSON).hexdigest()
    # Mismo fichero, mismos ids y huellas (estabilidad), y sustituye en vez de duplicar.
    r2 = await _subir(autora, proy, art, "log.json", LOG_JSON)
    assert r2.json()["replaced"] is True
    assert {i["item_key"]: i["content_sha256"] for i in r2.json()["items"]} == \
        {k: v["content_sha256"] for k, v in items.items()}
    g = await _llamar(autora, proy, art, "GET", "/results")
    assert g.json()["counts"] == {"tables": 1, "metrics": 2}


@pytest.mark.asyncio
async def test_csv_y_markdown(db):
    autora, proy, art = await _entorno()
    r = await _subir(autora, proy, art, "datos.csv", b"a;b\n1;2\n3;4\n")
    assert r.status_code == 201 and r.json()["items"][0]["content"]["columns"] == ["a", "b"]
    md = ("## Resultados principales\n\n| modelo | acc |\n|---|---|\n| A | 0.9 |\n\n"
          "- recall: 0.7\n- latencia = 12 ms\n\n| x |\n|---|\n| 1 |\n").encode()
    r = await _subir(autora, proy, art, "r.md", md)
    items = {i["item_key"]: i for i in r.json()["items"]}
    assert set(items) == {"T1", "T2", "M1", "M2"}
    assert items["T1"]["label"] == "Resultados principales"
    assert items["M2"]["content"] == {"value": "12", "unit": "ms"}


def test_hash_independiente_del_orden_de_claves():
    assert content_sha256({"a": 1, "b": 2}) == content_sha256({"b": 2, "a": 1})


@pytest.mark.asyncio
@pytest.mark.parametrize("nombre,contenido,estado,codigo", [
    ("l.xlsx", b"x", 415, "results_format_unsupported"),
    ("l.csv", b"\x00\x01binario", 400, "results_unreadable"),
    ("l.json", b"{no es json", 422, "results_unreadable"),
    ("l.csv", b"   \n", 422, "results_empty"),
    ("l.md", b"solo prosa sin tablas", 422, "results_empty"),
    ("l.json", b'{"a": {"b": 1}}', 422, "results_unreadable"),
    ("l.csv", b"a\n" + b"x" * 600 + b"\n", 422, "results_cell_too_long"),
    ("l.csv", b"a\n" + b"1\n" * (results_log.MAX_BYTES // 2 + 10), 413, "results_too_large"),
], ids=lambda v: v if isinstance(v, (str, int)) else "bytes")
async def test_log_invalido_se_rechaza_con_codigo(db, nombre, contenido, estado, codigo):
    autora, proy, art = await _entorno()
    r = await _subir(autora, proy, art, nombre, contenido)
    assert r.status_code == estado and r.json()["detail"]["code"] == codigo, r.text
    async with AsyncSessionLocal() as s:
        assert not (await s.execute(select(ArticleResultsItemModel))).scalars().all()


def test_limites_de_cantidad_y_celdas():
    muchas = json.dumps({"tables": [{"name": f"t{i}", "columns": ["a"], "rows": [[1]]}
                                    for i in range(results_log.MAX_TABLES + 1)]}).encode()
    with pytest.raises(results_log.ResultsError) as e:
        results_log.parse("l.json", muchas)
    assert e.value.code == "results_too_many_items"
    grande = ("a,b\n" + "1,2\n" * 3000).encode()
    with pytest.raises(results_log.ResultsError) as e:
        results_log.parse("l.csv", grande)
    assert e.value.code == "results_table_too_large"


@pytest.mark.asyncio
async def test_log_aislamiento_permisos_borrado_y_publicado(db):
    autora, proy, art = await _entorno()
    otra = await _proyecto("Otro", owner_id=autora.id)
    assert (await _subir(autora, proy, art, "l.csv", b"a\n1\n", proyecto_header=otra.id)).status_code == 404
    ajena = await _usuario("ajena@ejemplo.com", UserRole.REDACTOR)
    assert (await _subir(ajena, proy, art, "l.csv", b"a\n1\n")).status_code in (403, 404)
    assert (await _llamar(autora, proy, art, "GET", "/results", proyecto_header=otra.id)).status_code == 404
    assert (await _subir(autora, proy, art, "l.csv", b"a\n1\n")).status_code == 201
    assert (await _llamar(autora, proy, art, "DELETE", "/results")).status_code == 204
    assert (await _llamar(autora, proy, art, "GET", "/results")).json()["items"] == []
    await _subir(autora, proy, art, "l.csv", b"a\n1\n")
    async with AsyncSessionLocal() as s:
        a = await s.get(type(art), art.id)
        a.status = ArticleStatus.PUBLISHED
        await s.commit()
    assert (await _subir(autora, proy, art, "l.csv", b"a\n2\n")).status_code == 409
    assert (await _llamar(autora, proy, art, "DELETE", "/results")).status_code == 409
