"""Tablas de la propuesta: extracción, revisión, límites y composición (SPEC-046 / T34.8: AC15, AC16, AC18, AC22)."""
import asyncio

import pytest

import app.platform.llm as llm
from app.modules.agents.adapters import redactor
from app.modules.agents.domain import pipeline_templates
from app.platform import author_tables as at
from app.platform import proposal_tables as pt
from app.platform.capabilities import binding

SLUG = "paper-cientifico"
PAQUETE = pipeline_templates.package(SLUG)


def pdf_con_lineas(lineas):
    """PDF de una página; cada línea es una lista de `(x, texto)` (columnas por posición)."""
    ops, y = [], 180
    for celdas in lineas:
        ops += [f"BT /F1 9 Tf {x} {y} Td ({txt}) Tj ET" for x, txt in celdas]
        y -= 12
    contenido = "\n".join(ops).encode()
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 400 200] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(contenido) + contenido + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offs = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offs)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % (len(objs) + 1, xref)
    return out


def fila(*celdas):
    return [(20 + 110 * i, c) for i, c in enumerate(celdas)]


MD = """# Propuesta

## Evidencia preliminar

Tabla 1: Latencia por modo

| Modo | p50 (ms) | p95 (ms) |
|------|:--:|---|
| rápido | 120 | 340 |
| lento \\| x | 900,5 | 1.200 |

```
| a | b |
|---|---|
| no | tabla |
```

Texto suelto con | una barra.
"""

TEX = r"""\section{Diseño propuesto}
% | a & b \\ comentario
\begin{table}[h]
\centering
\caption{Latencia \textbf{medida} al 95\%}
\begin{tabular}{lrr}
\toprule
Modo & p50 & p95 \\
\midrule
rápido & 120 & 340 \\[2pt]
lento & 900 & 1\,200 \\
\bottomrule
\end{tabular}
\end{table}
\begin{tabular}{ll}
A & \multicolumn{2}{c}{B} \\
1 & 2 \\
\end{tabular}
"""


# ── Extracción ──────────────────────────────────────────────────────────────

def test_markdown_se_lee_exacto_con_rotulo_y_encabezado_y_nace_confirmado():
    (t,) = pt.extract_markdown(MD)
    assert t["header"] == ["Modo", "p50 (ms)", "p95 (ms)"]
    assert t["rows"] == [["rápido", "120", "340"], ["lento | x", "900,5", "1.200"]]
    assert t["caption"] == "Tabla 1: Latencia por modo" and t["heading"] == "Evidencia preliminar"
    assert (t["source"], t["readable"], t["status"]) == ("markdown", True, "confirmed")


def test_markdown_con_filas_desiguales_no_se_adivina():
    (t,) = pt.extract_markdown("| a | b |\n|---|---|\n| 1 | 2 | 3 |\n| 4 |\n")
    assert t["readable"] is False and t["problem"] == "ragged_rows" and t["status"] == "pending"
    assert "| 1 | 2 | 3 |" in t["raw"]


def test_latex_se_lee_con_rotulo_de_la_tabla_flotante_y_las_celdas_limpias():
    primera, segunda = pt.extract_latex(TEX)
    assert primera["caption"] == "Latencia medida al 95%" and primera["heading"] == "Diseño propuesto"
    assert primera["header"] == ["Modo", "p50", "p95"]
    assert primera["rows"] == [["rápido", "120", "340"], ["lento", "900", "1 200"]]
    assert (primera["readable"], primera["status"]) == (True, "confirmed")
    # \multicolumn: no se sabe leer con exactitud, se avisa y se conserva el original.
    assert segunda["readable"] is False and segunda["problem"] == "unsupported_latex"
    assert "\\multicolumn" in segunda["raw"] and segunda["status"] == "pending"


def test_latex_con_macros_desconocidas_o_anidada_queda_sin_leer():
    (a,) = pt.extract_latex(r"\begin{tabular}{ll}x & \num{3} \\ y & z \\ \end{tabular}")
    assert a["readable"] is False and a["problem"] == "unsupported_latex"
    (b,) = pt.extract_latex(
        r"\begin{tabular}{l}\begin{tabular}{l}x\\\end{tabular}\\ y\\\end{tabular}")
    assert b["readable"] is False


def test_pdf_se_lee_por_heuristica_y_no_se_usa_hasta_confirmar():
    raw = pdf_con_lineas([
        [(20, "3 Evidencia preliminar")], [(20, "Table 1: Latencia")],
        fila("Modo", "p50", "p95"), fila("rapido", "120", "340"), fila("lento", "900", "1200"),
    ])
    (t,) = pt.extract_pdf(raw)
    assert t["header"] == ["Modo", "p50", "p95"] and t["rows"][1] == ["lento", "900", "1200"]
    assert t["caption"] == "Table 1: Latencia" and t["heading"] == "3 Evidencia preliminar"
    assert (t["source"], t["page"], t["readable"], t["status"]) == ("pdf", 1, True, "pending")


def test_pdf_con_una_celda_vacia_queda_sin_leer_no_inventada():
    raw = pdf_con_lineas([
        fila("Modo", "p50", "p95"), [(20, "rapido"), (240, "340")], fila("lento", "900", "1200"),
    ])
    (t,) = pt.extract_pdf(raw)
    assert t["readable"] is False and t["problem"] == "ragged_rows" and "rapido" in t["raw"]


def test_pdf_sin_tablas_o_con_prosa_no_inventa_ninguna():
    assert pt.extract_pdf(pdf_con_lineas([[(20, "Solo prosa de un parrafo normal.")]])) == []
    # dos líneas con columnas no son una tabla
    assert pt.extract_pdf(pdf_con_lineas([fila("a", "b"), fila("c", "d")])) == []


def test_demasiadas_tablas_para_guardarlas_se_rechazan():
    texto = "\n".join("| a | b |\n|---|---|\n| 1 | 2 |\n" for _ in range(pt.MAX_STORED_TABLES + 1))
    with pytest.raises(pt.TablesError) as e:
        pt.extract("p.md", texto.encode(), texto)
    assert e.value.status == 422 and e.value.code == "proposal_too_many_tables"


# ── Revisión ────────────────────────────────────────────────────────────────

class Art:
    def __init__(self, tables):
        self.proposal_tables = tables


def _pdf_table():
    raw = pdf_con_lineas([fila("Modo", "p50"), fila("a", "1"), fila("b", "2")])
    return pt.extract_pdf(raw)


def test_revisar_corrige_celdas_ubica_marca_y_confirma():
    art = Art(_pdf_table())
    t = pt.update(art, "t1", {"rows": [["a", "10"], ["b", "2"]], "section": "problem",
                              "measurements": True, "caption": "Mi tabla"})
    assert t["edited"] and t["rows"][0] == ["a", "10"] and t["status"] == "pending"
    t = pt.update(art, "t1", {"status": "confirmed"})
    assert t["status"] == "confirmed" and art.proposal_tables[0]["measurements"] is True


def test_confirmar_una_tabla_sin_leer_se_rechaza_hasta_corregirla():
    art = Art(pt.extract_markdown("| a | b |\n|---|---|\n| 1 | 2 | 3 |\n"))
    with pytest.raises(pt.TablesError) as e:
        pt.update(art, "t1", {"status": "confirmed"})
    assert e.value.code == "table_unreadable"
    pt.update(art, "t1", {"header": ["a", "b", "c"], "rows": [["1", "2", "3"]]})
    assert art.proposal_tables[0]["readable"] is True
    assert pt.update(art, "t1", {"status": "confirmed"})["status"] == "confirmed"


@pytest.mark.parametrize("patch,code", [
    ({"rows": [["1"]], "header": ["a", "b"]}, "table_ragged_rows"),
    ({"rows": [], "header": ["a"]}, "table_empty"),
    ({"status": "otro"}, "table_invalid"),
    ({"section": "Mala Seccion"}, "table_invalid"),
    ({"measurements": "si"}, "table_invalid"),
])
def test_una_revision_invalida_se_rechaza(patch, code):
    art = Art(pt.extract_markdown("| a | b |\n|---|---|\n| 1 | 2 |\n"))
    with pytest.raises(pt.TablesError) as e:
        pt.update(art, "t1", patch)
    assert e.value.status == 422 and e.value.code == code
    with pytest.raises(pt.TablesError) as e:
        pt.update(art, "t9", {"status": "discarded"})
    assert e.value.status == 404


def _tabla(n_filas=1, n_cols=2):
    return {"id": "x", "status": "confirmed", "readable": True, "header": ["h"] * n_cols,
            "rows": [["c"] * n_cols for _ in range(n_filas)]}


def test_ac22_mas_de_20_tablas_o_2000_celdas_no_se_ejecutan_hasta_descartar():
    assert pt.limit_problem([_tabla() for _ in range(20)]) is None
    codigo, mensaje = pt.limit_problem([_tabla() for _ in range(21)])
    assert codigo == "too_many_tables" and "21" in mensaje
    assert pt.limit_problem([_tabla() for _ in range(21)][:20] + [{**_tabla(), "status": "discarded"}]) is None
    # 2 001 celdas: 1 de cabecera + 2 000 de filas
    assert pt.limit_problem([_tabla(n_filas=1000, n_cols=2)])[0] == "too_many_cells"
    assert pt.limit_problem([_tabla(n_filas=999, n_cols=2)]) is None
    # las descartadas no cuentan
    assert pt.limit_problem([{**_tabla(n_filas=1000), "status": "discarded"}]) is None


# ── Composición (AC15, AC18) ────────────────────────────────────────────────

def _t(n, header, rows, **kw):
    base = {"id": f"t{n}", "status": "confirmed", "readable": True, "caption": "", "header": header,
            "rows": rows, "section": None, "measurements": False}
    base.update(kw)
    return base


DISENO = (
    "# Título\n\n## Resumen\n\nR.\n\n## Problema\n\nP.\n\n## Trabajo relacionado\n\nW.\n\n"
    "## Diseño propuesto\n\nD.\n\n### Detalle\n\nX.\n\n## Plan de validación\n\nV.\n\n"
    "## Riesgos y limitaciones\n\nL.\n\n## Referencias\n\n1. A."
)
SECCIONES_DISENO = at.target_sections(PAQUETE, "design_proposal")


def test_las_secciones_del_tipo_salen_de_la_plantilla_y_la_de_mediciones_es_la_declarada():
    assert [s.id for s in SECCIONES_DISENO] == [
        "problem", "related_work", "preliminary_evidence", "proposed_design", "validation_plan",
        "risks_limitations"]
    assert at.measurements_section(SECCIONES_DISENO).id == "preliminary_evidence"
    sistema = at.target_sections(PAQUETE, "system_description")
    assert at.measurements_section(sistema).id == "illustrative_evaluation"
    # el tipo por defecto usa las secciones de gate.structure; no tiene sección de mediciones
    por_defecto = at.target_sections(PAQUETE, "empirical")
    assert [s.id for s in por_defecto] == ["introduction", "methods", "results", "discussion"]
    assert at.measurements_section(por_defecto) is None


def test_ac15_la_tabla_va_a_su_seccion_con_las_mismas_celdas_y_sin_llamar_al_llm(monkeypatch):
    def explota(*a, **k):
        raise AssertionError("las tablas del autor no pasan por el LLM")

    monkeypatch.setattr(llm, "call_llm", explota)
    monkeypatch.setattr(llm, "call_llm_stream", explota)
    tabla = _t(1, ["Modo", "p|50"], [["rápido", "120,5"], ["lento", ""]], section="proposed_design",
               caption="Latencia")
    c = at.compose(DISENO, [tabla], SECCIONES_DISENO, "es")
    assert c.warnings == [] and c.inserted == [{"id": "t1", "number": 1, "section": "proposed_design"}]
    assert "**Tabla: Latencia**" in c.text
    assert "| Modo | p\\|50 |\n| --- | --- |\n| rápido | 120,5 |\n| lento |  |" in c.text
    # al final de la sección (tras su subsección) y antes de la siguiente
    assert c.text.index("X.") < c.text.index("| Modo |") < c.text.index("## Plan de validación")
    # idempotente
    assert at.compose(c.text, [tabla], SECCIONES_DISENO, "es").text == c.text


def test_ac15_tabla_sin_leer_o_sin_ubicar_se_avisa_y_no_se_rehace():
    tablas = [
        _t(1, ["a"], [["1"]], section="problem", status="pending"),
        _t(2, [], [], readable=False, section="problem"),
        _t(3, ["a"], [["1"]]),
        _t(4, ["a"], [["1"]], section="no_existe"),
        _t(5, ["a"], [["1"]], section="validation_plan", status="discarded"),
    ]
    c = at.compose(DISENO, tablas, SECCIONES_DISENO, "es")
    assert [(w["number"], w["reason"]) for w in c.warnings] == [
        (1, "unconfirmed"), (2, "unreadable"), (3, "no_section"), (4, "unknown_section")]
    assert c.inserted == []
    assert c.text.count("|") == 0 and "Tabla" not in c.text


def test_una_seccion_que_el_borrador_no_trae_se_avisa():
    c = at.compose("## Problema\n\nP.", [_t(1, ["a"], [["1"]], section="validation_plan")],
                   SECCIONES_DISENO, "es")
    assert [w["reason"] for w in c.warnings] == ["section_not_in_draft"] and "|" not in c.text


def test_ac18_mediciones_en_evidencia_preliminar_entre_trabajo_relacionado_y_diseno():
    tabla = _t(1, ["a"], [["1"]], measurements=True, section="problem")
    c = at.compose(DISENO, [tabla], SECCIONES_DISENO, "es")
    assert c.inserted[0]["section"] == "preliminary_evidence"
    t = c.text
    assert t.index("## Trabajo relacionado") < t.index("## Evidencia preliminar") < t.index("## Diseño propuesto")
    assert t.index("## Evidencia preliminar") < t.index("| a |") < t.index("## Diseño propuesto")
    assert t.rstrip().endswith("1. A.")


def test_ac18_en_ingles_y_en_evaluacion_ilustrativa_entre_estado_y_limitaciones():
    sistema = at.target_sections(PAQUETE, "system_description")
    borrador = ("## Abstract\n\nR.\n\n## Architecture\n\nA.\n\n## Implementation status\n\nS.\n\n"
                "## Limitations\n\nL.\n\n## Availability\n\nV.\n\n## References\n\n1. A.")
    c = at.compose(borrador, [_t(1, ["a"], [["1"]], measurements=True)], sistema, "en")
    t = c.text
    assert t.index("## Implementation status") < t.index("## Illustrative evaluation") < t.index("## Limitations")
    assert "**Table 1**" in t


def test_ac18_sin_tablas_de_mediciones_la_seccion_no_existe_aunque_el_modelo_la_escriba():
    con_seccion = DISENO.replace("## Diseño propuesto", "## Evidencia preliminar\n\nInventada.\n\n## Diseño propuesto")
    c = at.compose(con_seccion, [_t(1, ["a"], [["1"]], section="problem")], SECCIONES_DISENO, "es")
    assert "Evidencia preliminar" not in c.text and c.removed_sections == ["preliminary_evidence"]
    sin_tablas = at.compose(con_seccion, [], SECCIONES_DISENO, "es")
    assert "Evidencia preliminar" not in sin_tablas.text
    # una marcada pero sin confirmar tampoco cuenta
    pendiente = at.compose(DISENO, [_t(1, ["a"], [["1"]], measurements=True, status="pending")],
                           SECCIONES_DISENO, "es")
    assert "Evidencia preliminar" not in pendiente.text and pendiente.warnings[0]["reason"] == "unconfirmed"


def test_una_tabla_que_el_modelo_reprodujo_no_se_duplica():
    copia = "**Tabla: Latencia**\n\n| Modo | p50 |\n| --- | --- |\n| a | 1 |\n"
    borrador = DISENO.replace("D.\n", "D.\n\n" + copia)
    tabla = _t(1, ["Modo", "p50"], [["a", "1"]], section="proposed_design", caption="Latencia")
    c = at.compose(borrador, [tabla], SECCIONES_DISENO, "es")
    assert c.text.count("| a | 1 |") == 1 and c.text.count("Latencia") == 1


def test_tipo_por_defecto_inserta_en_la_seccion_de_gate_structure():
    secciones = at.target_sections(PAQUETE, None)
    borrador = "## Introducción\n\nI.\n\n## Metodología\n\nM.\n\n## Resultados\n\nR.\n\n## Referencias\n\n1. A."
    c = at.compose(borrador, [_t(1, ["a"], [["1"]], section="methods")], secciones, "es")
    assert c.warnings == [] and c.text.index("## Metodología") < c.text.index("| a |") < c.text.index("## Resultados")


def test_sugerencia_de_seccion_por_el_encabezado_de_la_propuesta():
    assert at.suggest_section("3. Evidencia preliminar", SECCIONES_DISENO) == "preliminary_evidence"
    assert at.suggest_section("Algo distinto", SECCIONES_DISENO) is None


# ── El Redactor ─────────────────────────────────────────────────────────────

PROMPTS: list = []


def _estado(tipo, borrador, **extra):
    async def stream(prompt, **kw):
        PROMPTS.append(prompt)
        llm._anotar_motivo_parada("stop")
        yield borrador

    async def buscar(**kw):
        return []

    st = {
        "title": "T", "keywords": [], "research_data": "", "sources": [], "agent_settings": {},
        "article_id": None, "_log": lambda *a, **k: None, "project_slug": SLUG, "paper_type": tipo,
        binding.CLAVE_ESTADO: binding.CapabilityBundle({"llm_stream": stream, "rag_results": buscar}),
    }
    st.update(extra)
    return st


def test_el_redactor_inserta_las_tablas_confirmadas_y_no_las_sin_confirmar():
    PROMPTS.clear()
    logs = []
    tablas = [
        _t(1, ["Modo", "p50"], [["a", "123456"]], section="proposed_design", caption="Latencia"),
        _t(2, ["x"], [["999777"]], section="proposed_design", status="pending"),
        _t(3, ["m"], [["42"]], measurements=True),
    ]
    st = _estado("design_proposal", DISENO, author_tables=tablas, _log=lambda m, l="info": logs.append((m, l)))
    out = asyncio.run(redactor.run_redactor(st))
    t = out["draft_text"]
    assert "| a | 123456 |" in t and "| m |" in t and "999777" not in t
    assert t.index("## Evidencia preliminar") < t.index("| m |") < t.index("## Diseño propuesto")
    # el modelo no recibe las celdas, solo que las inserta la plataforma
    assert "123456" not in PROMPTS[0] and "Tablas del autor" in PROMPTS[0]
    assert "OPCIONAL: inclúyela en este lugar con un párrafo breve" in PROMPTS[0]
    assert any(l == "warning" and "no está confirmada" in m for m, l in logs)
    assert out["citation_check"]["author_tables"]["inserted"][0]["id"] == "t1"


def test_el_redactor_pide_no_escribir_la_seccion_de_mediciones_si_no_hay_tablas():
    PROMPTS.clear()
    asyncio.run(redactor.run_redactor(_estado("design_proposal", DISENO, author_tables=[])))
    assert "NO la escribas: el autor no aportó mediciones" in PROMPTS[0]


def test_sin_tablas_ni_tipo_el_redactor_no_cambia():
    PROMPTS.clear()
    borrador = ("## Introducción\n\nTexto.\n\n## Metodología\n\nTexto.\n\n## Resultados\n\nTexto.\n\n"
                "## Discusión\n\nTexto.\n\n## Referencias\n\n1. A.")
    out = asyncio.run(redactor.run_redactor(_estado(None, borrador)))
    assert out["draft_text"].strip() == borrador and "Tablas del autor" not in PROMPTS[0]
