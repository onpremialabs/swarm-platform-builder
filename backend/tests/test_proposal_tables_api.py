"""API de las tablas de la propuesta: subida, revisión, retoma y límites (SPEC-046 / T34.8: AC15, AC16, AC22)."""
import pytest

from test_author_proposal import _pdf, _subir
from test_paper_type_run import _entorno, _run, _leer, FLUJO  # noqa: F401
from test_planner_launch import _nuevo_cliente, lanzados  # noqa: F401
from test_project_isolation import _cabeceras, _proyecto, _token, _usuario, db  # noqa: F401
from test_proposal_tables import MD, TEX, fila, pdf_con_lineas
from app.models import UserRole

TABLA_MD = "| a | b |\n|---|---|\n| 1 | 2 |\n\n"


async def _api(autora, proy, art, metodo, ruta, **kw):
    async with _nuevo_cliente() as ac:
        h = _cabeceras(await _token(ac, autora.email), proy.id)
        return await getattr(ac, metodo)(f"/api/v1/articles/{art.id}/proposal{ruta}", headers=h, **kw)


@pytest.mark.asyncio
@pytest.mark.parametrize("nombre,contenido,fuente,estado", [
    ("p.md", MD.encode(), "markdown", "confirmed"),
    ("p.tex", TEX.encode(), "latex", "confirmed"),
    ("p.pdf", pdf_con_lineas([fila("Modo", "p50"), fila("a", "1"), fila("b", "2")]), "pdf", "pending"),
])
async def test_ac16_las_tablas_de_los_tres_formatos_se_ven_antes_de_ejecutar(db, nombre, contenido, fuente, estado):
    autora, proy, art = await _entorno()
    r = await _subir(autora, proy, art, nombre, contenido)
    assert r.status_code == 201 and r.json()["proposal"]["tables"]["total"] >= 1
    g = await _api(autora, proy, art, "get", "/tables", params={"paper_type": "design_proposal"})
    assert g.status_code == 200, g.text
    cuerpo = g.json()
    primera = cuerpo["tables"][0]
    assert (primera["source"], primera["status"]) == (fuente, estado)
    assert {"problem", "related_work", "preliminary_evidence"} <= {s["id"] for s in cuerpo["sections"]}
    assert cuerpo["limits"] == {"max_tables": 20, "max_cells": 2000} and cuerpo["problem"] is None


@pytest.mark.asyncio
async def test_ac16_la_revision_se_guarda_y_se_retoma_y_la_sugerencia_sale_del_encabezado(db):
    autora, proy, art = await _entorno()
    await _subir(autora, proy, art, "p.md", MD.encode())
    r = await _api(autora, proy, art, "patch", "/tables/t1", json={
        "rows": [["rápido", "121", "340"]], "section": "proposed_design", "measurements": True,
        "caption": "Corregida"})
    assert r.status_code == 200, r.text
    # «retomar»: otra consulta (otra sesión) devuelve lo mismo
    g = (await _api(autora, proy, art, "get", "/tables", params={"paper_type": "design_proposal"})).json()
    t = g["tables"][0]
    assert t["rows"] == [["rápido", "121", "340"]] and t["edited"] and t["measurements"] is True
    assert (t["section"], t["caption"]) == ("proposed_design", "Corregida")
    assert t["suggested_section"] == "preliminary_evidence"  # por el encabezado «Evidencia preliminar»
    assert (await _leer(art)).proposal_tables[0]["caption"] == "Corregida"


@pytest.mark.asyncio
async def test_ac16_una_tabla_de_pdf_no_se_confirma_sola_y_la_ilegible_no_se_confirma_sin_corregir(db):
    autora, proy, art = await _entorno()
    await _subir(autora, proy, art, "p.pdf", pdf_con_lineas([
        fila("Modo", "p50", "p95"), [(20, "rapido"), (240, "340")], fila("lento", "900", "1200")]))
    t = (await _api(autora, proy, art, "get", "/tables")).json()["tables"][0]
    assert t["status"] == "pending" and t["readable"] is False
    r = await _api(autora, proy, art, "patch", "/tables/t1", json={"status": "confirmed"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "table_unreadable"
    r = await _api(autora, proy, art, "patch", "/tables/t1", json={
        "rows": [["rapido", "", "340"], ["lento", "900", "1200"]]})
    assert r.status_code == 200 and r.json()["table"]["readable"] is True
    r = await _api(autora, proy, art, "patch", "/tables/t1", json={"status": "confirmed"})
    assert r.json()["table"]["status"] == "confirmed"


@pytest.mark.asyncio
async def test_sustituir_o_quitar_la_propuesta_anula_las_tablas_revisadas(db):
    autora, proy, art = await _entorno()
    await _subir(autora, proy, art, "a.md", TABLA_MD.encode())
    await _api(autora, proy, art, "patch", "/tables/t1", json={"section": "problem", "caption": "X"})
    assert (await _leer(art)).proposal_tables[0]["section"] == "problem"
    await _subir(autora, proy, art, "b.md", (TABLA_MD * 2).encode())
    nuevas = (await _leer(art)).proposal_tables
    assert len(nuevas) == 2 and all(t["section"] is None and t["caption"] == "" for t in nuevas)
    assert (await _api(autora, proy, art, "delete", "")).status_code == 204
    assert (await _leer(art)).proposal_tables is None
    assert (await _api(autora, proy, art, "get", "/tables")).json()["tables"] == []


@pytest.mark.asyncio
async def test_aislamiento_por_proyecto_y_permisos_de_las_tablas(db):
    autora, proy, art = await _entorno()
    await _subir(autora, proy, art, "p.md", TABLA_MD.encode())
    otra = await _proyecto("Otro", owner_id=autora.id)
    async with _nuevo_cliente() as ac:
        h = _cabeceras(await _token(ac, autora.email), otra.id)
        assert (await ac.get(f"/api/v1/articles/{art.id}/proposal/tables", headers=h)).status_code == 404
        assert (await ac.patch(f"/api/v1/articles/{art.id}/proposal/tables/t1", headers=h,
                               json={"status": "discarded"})).status_code == 404
    ajena = await _usuario("ajena@ejemplo.com", UserRole.REDACTOR)
    r = await _api(ajena, proy, art, "patch", "/tables/t1", json={"status": "discarded"})
    assert r.status_code in (403, 404)
    assert (await _leer(art)).proposal_tables[0]["status"] == "confirmed"


@pytest.mark.asyncio
async def test_ac22_mas_de_20_tablas_avisa_y_no_ejecuta_hasta_descartar(db, lanzados):
    autora, proy, art = await _entorno()
    await _subir(autora, proy, art, "p.md", (TABLA_MD * 22).encode())
    g = (await _api(autora, proy, art, "get", "/tables")).json()
    assert g["counts"]["active"] == 22 and g["problem"] == "too_many_tables"
    r = await _run(autora, proy, art, paper_type="design_proposal")
    assert r.status_code == 422 and r.json()["detail"]["code"] == "too_many_tables"
    assert lanzados == []  # no corrió ningún agente
    d = await _api(autora, proy, art, "post", "/tables/discard", json={"ids": ["t21", "t22"]})
    assert d.status_code == 200 and d.json()["counts"]["active"] == 20
    assert (await _api(autora, proy, art, "post", "/tables/discard", json={"ids": ["zzz"]})).status_code == 404
    r = await _run(autora, proy, art, paper_type="design_proposal")
    assert r.status_code == 200, r.text
    assert len(lanzados[0]["author_tables"]) == 20  # las descartadas no viajan


@pytest.mark.asyncio
async def test_ac22_mas_de_2000_celdas_no_se_ejecuta(db, lanzados):
    autora, proy, art = await _entorno()
    grande = "| a | b |\n|---|---|\n" + "| 1 | 2 |\n" * 1000 + "\n"
    await _subir(autora, proy, art, "p.md", grande.encode())
    r = await _run(autora, proy, art, paper_type="design_proposal")
    assert r.status_code == 422 and r.json()["detail"]["code"] == "too_many_cells" and lanzados == []
    await _api(autora, proy, art, "patch", "/tables/t1", json={"status": "discarded"})
    assert (await _run(autora, proy, art, paper_type="design_proposal")).status_code == 200


@pytest.mark.asyncio
async def test_la_ejecucion_lleva_las_tablas_con_su_revision(db, lanzados):
    autora, proy, art = await _entorno()
    await _subir(autora, proy, art, "p.pdf", pdf_con_lineas([fila("Modo", "p50"), fila("a", "1"), fila("b", "2")]))
    await _api(autora, proy, art, "patch", "/tables/t1", json={"section": "proposed_design"})
    r = await _run(autora, proy, art, paper_type="design_proposal")
    assert r.status_code == 200, r.text
    (t,) = lanzados[0]["author_tables"]
    assert t["status"] == "pending" and t["section"] == "proposed_design" and t["rows"] == [["a", "1"], ["b", "2"]]


@pytest.mark.asyncio
async def test_demasiadas_tablas_para_guardar_rechaza_la_subida(db):
    autora, proy, art = await _entorno()
    r = await _subir(autora, proy, art, "p.md", (TABLA_MD * 201).encode())
    assert r.status_code == 422 and r.json()["detail"]["code"] == "proposal_too_many_tables"
    assert (await _leer(art)).proposal_text is None
