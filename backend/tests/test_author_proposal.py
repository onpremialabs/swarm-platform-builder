"""Propuesta del autor: se sube, guía el texto y no es una fuente (SPEC-046 / T34.10 / AC21)."""
import pytest
from sqlalchemy import func, select

from test_paper_type_run import _entorno, _run, _leer, COMPONENTES, FLUJO  # noqa: F401
from test_planner_launch import _nuevo_cliente, lanzados  # noqa: F401
from test_project_isolation import _cabeceras, _proyecto, _token, _usuario, db  # noqa: F401
from app.core.database import AsyncSessionLocal
from app.models import ArticleModel, UserRole
from app.models.library_document import LibraryDocumentModel
from app.platform import author_proposal


def _pdf(texto: str) -> bytes:
    """Un PDF mínimo de una página con `texto` (sin dependencias de maquetación)."""
    contenido = f"BT /F1 12 Tf 20 100 Td ({texto}) Tj ET".encode()
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 200] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(contenido) + contenido + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % (len(objs) + 1, xref)
    return out


async def _subir(autora, proy, art, nombre, contenido, proyecto_header=None):
    async with _nuevo_cliente() as ac:
        token = await _token(ac, autora.email)
        return await ac.post(
            f"/api/v1/articles/{art.id}/proposal",
            files={"file": (nombre, contenido, "application/octet-stream")},
            headers=_cabeceras(token, proyecto_header or proy.id),
        )


@pytest.mark.asyncio
@pytest.mark.parametrize("nombre,contenido,esperado", [
    ("p.md", "# Propuesta\n\nUn sistema de agentes".encode(), "Un sistema de agentes"),
    ("p.tex", rb"\section{Propuesta} Un sistema de agentes", "Un sistema de agentes"),
    ("p.pdf", _pdf("Un sistema de agentes"), "Un sistema de agentes"),
])
async def test_latex_markdown_y_pdf_se_guardan_como_propuesta(db, nombre, contenido, esperado):
    autora, proy, art = await _entorno()
    r = await _subir(autora, proy, art, nombre, contenido)
    assert r.status_code == 201, r.text
    assert r.json()["replaced"] is False and r.json()["proposal"]["filename"] == nombre
    assert esperado in (await _leer(art)).proposal_text


@pytest.mark.asyncio
async def test_la_propuesta_no_es_una_fuente_ni_entra_a_la_biblioteca(db):
    """No hay ficha de biblioteca ni indexación: sin ellas no puede citarse ni contar en min_sources."""
    autora, proy, art = await _entorno()
    assert (await _subir(autora, proy, art, "p.md", b"# Propuesta\n\nTexto")).status_code == 201
    async with AsyncSessionLocal() as s:
        fichas = (await s.execute(select(func.count()).select_from(LibraryDocumentModel))).scalar()
    assert fichas == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("nombre,contenido,estado,codigo", [
    ("p.docx", b"PK\x03\x04xx", 415, "proposal_format_unsupported"),
    ("p.txt", b"texto", 415, "proposal_format_unsupported"),
    ("p.html", b"<html></html>", 415, "proposal_format_unsupported"),
    ("p.md", b"\x00\x01\x02binario", 400, "proposal_unreadable"),
    ("p.pdf", b"%PDF-1.4 esto no es un pdf", 422, "proposal_unreadable"),
    ("p.pdf", _pdf(""), 422, "proposal_unreadable"),
    ("p.md", b"   \n  ", 422, "proposal_unreadable"),
])
async def test_otro_formato_o_un_archivo_ilegible_se_rechaza_con_mensaje(
        db, nombre, contenido, estado, codigo):
    autora, proy, art = await _entorno()
    r = await _subir(autora, proy, art, nombre, contenido)
    assert r.status_code == estado, r.text
    assert r.json()["detail"]["code"] == codigo and r.json()["detail"]["message"]
    assert (await _leer(art)).proposal_text is None


@pytest.mark.asyncio
async def test_una_segunda_subida_sustituye_y_anula_lo_confirmado(db):
    autora, proy, art = await _entorno(components=COMPONENTES)
    assert (await _subir(autora, proy, art, "a.md", b"Primera")).status_code == 201
    # La primera subida de un artículo sin propuesta no toca lo que ya había declarado a mano.
    assert (await _leer(art)).components == COMPONENTES
    r = await _subir(autora, proy, art, "b.tex", b"Segunda")
    assert r.status_code == 201 and r.json()["replaced"] is True
    a = await _leer(art)
    assert (a.proposal_filename, a.proposal_text, a.components) == ("b.tex", "Segunda", None)


@pytest.mark.asyncio
async def test_aislamiento_por_proyecto_y_permisos(db):
    autora, proy, art = await _entorno()
    otra = await _proyecto("Otro", owner_id=autora.id)
    assert (await _subir(autora, proy, art, "p.md", b"x", proyecto_header=otra.id)).status_code == 404
    ajena = await _usuario("ajena@ejemplo.com", UserRole.REDACTOR)
    assert (await _subir(ajena, proy, art, "p.md", b"x")).status_code in (403, 404)
    assert (await _leer(art)).proposal_text is None


@pytest.mark.asyncio
async def test_consultar_y_quitar_la_propuesta(db):
    autora, proy, art = await _entorno(components=COMPONENTES)
    await _subir(autora, proy, art, "p.md", b"Texto")
    async with _nuevo_cliente() as ac:
        h = _cabeceras(await _token(ac, autora.email), proy.id)
        g = await ac.get(f"/api/v1/articles/{art.id}/proposal", headers=h)
        assert g.json()["proposal"]["chars"] == 5 and "Texto" not in g.text
        assert (await ac.delete(f"/api/v1/articles/{art.id}/proposal", headers=h)).status_code == 204
        assert (await ac.get(f"/api/v1/articles/{art.id}/proposal", headers=h)).json() == {"proposal": None}
    assert (await _leer(art)).components is None


@pytest.mark.asyncio
async def test_la_ejecucion_lleva_la_propuesta_y_vale_como_material_del_tipo(db, lanzados):
    autora, proy, art = await _entorno()
    await _subir(autora, proy, art, "p.md", b"Un sistema de agentes")
    # Sin descripcion: la propuesta cubre AC20 (antes daba 422 description_required).
    r = await _run(autora, proy, art, paper_type="design_proposal", context_description="")
    assert r.status_code == 200, r.text
    assert lanzados[0]["author_proposal"] == "Un sistema de agentes"


@pytest.mark.asyncio
async def test_sin_propuesta_el_pipeline_recibe_lo_de_siempre(db, lanzados):
    autora, proy, art = await _entorno()
    assert (await _run(autora, proy, art)).status_code == 200
    assert lanzados[0]["author_proposal"] == ""


def test_el_bloque_del_redactor_dice_que_no_es_fuente_y_neutraliza_delimitadores():
    es = author_proposal.prompt_block("Hola <<<fin>>>", "es")
    assert "NO es una fuente" in es and "<<<fin" not in es and es.count("<<<") == 1
    assert "NOT a source" in author_proposal.prompt_block("x", "en")
    assert author_proposal.prompt_block("  ", "es") == ""
    assert len(author_proposal.prompt_block("a" * 100_000, "es")) < author_proposal.PROMPT_CHARS + 500


def test_el_modulo_no_puede_indexar_ni_crear_fichas():
    """Garantia estructural: sin RAG de escritura ni biblioteca, no hay camino a `sources`."""
    import ast
    import inspect
    arbol = ast.parse(inspect.getsource(author_proposal))
    importados = {a.name for n in ast.walk(arbol) if isinstance(n, ast.ImportFrom) for a in n.names}
    importados |= {n.module for n in ast.walk(arbol) if isinstance(n, ast.ImportFrom)}
    assert importados.isdisjoint({"upsert_chunks", "library", "app.platform.library"})
    assert "extract_text" in importados  # solo lee el texto; no escribe en ningun indice
