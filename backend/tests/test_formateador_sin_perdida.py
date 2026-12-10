"""SPEC-044 parte A: el Formateador no elimina ni altera texto (AC1-AC7).

Origen: un Formateador de 4B eliminó la sección Discusión y el pipeline siguió, porque la única
guarda aceptaba cualquier salida de al menos el 50 % del original. Estos tests fijan lo contrario:
el cuerpo sale idéntico salvo las marcas de cita, y una salida del modelo que no lo cumple se
descarta aunque mida más de la mitad.
"""
import pytest

from app.modules.agents.adapters import formateador
from app.platform import citation_style, manuscript

FUENTES = [
    {"doc_id": "d1", "title": "Efecto de la dieta", "authors": "Smith, J., Lee, K.", "year": "2020",
     "journal": "Diabetes Care", "url": "https://doi.org/10.1/a", "doi": "10.1/a"},
    {"doc_id": "d2", "title": "Ejercicio y glucemia", "authors": "Ruiz M, Pérez A, Gómez L", "year": "2021",
     "journal": "Lancet", "url": "https://doi.org/10.1/b", "doi": "10.1/b"},
]
MAPA = {"F1": {"doc_id": "d1"}, "F2": {"doc_id": "d2"}}

BORRADOR = """# Introducción

La HbA1c bajó un 1,1 % [F1]. Otro hallazgo relevante [F1, F2].

## Métodos

Se midió a 120 pacientes durante seis meses.

## Discusión

Los resultados contradicen lo previo [F2]. Esto es importante para la práctica.

## Referencias

Lista inventada por el modelo que debe desaparecer.

## Apéndice A

Datos adicionales que no deben perderse.
"""


def _estado(draft=BORRADOR, fmt="apa", **extra):
    return {"draft_text": draft, "scientific_format": fmt, "sources": [dict(s) for s in FUENTES],
            "citation_map": dict(MAPA), "agent_settings": {}, "_log": lambda *a, **k: None, **extra}


@pytest.fixture
def sin_llm(monkeypatch):
    llamadas = []

    async def _no(prompt, **kw):
        llamadas.append(prompt)
        raise AssertionError("el camino determinista no debe llamar al LLM")

    monkeypatch.setattr(formateador, "call_llm", _no)
    return llamadas


# ── manuscript: verificación y troceado ──────────────────────────────────────

def test_un_cambio_solo_de_citas_es_sin_perdida():
    original = "# T\n\nLa HbA1c bajó [F1]. Luego subió [F1, F2].\n\n## S\n\nOtro párrafo."
    reescrito = "# T\n\nLa HbA1c bajó (Smith, 2020). Luego subió (Smith, 2020; Ruiz, 2021).\n\n## S\n\nOtro párrafo."
    assert manuscript.is_lossless(original, reescrito).ok


def test_omitir_una_seccion_no_es_sin_perdida_aunque_mida_mas_del_50_por_ciento():
    """El fallo de origen: el umbral antiguo (>= 50 %) dejaba pasar esto."""
    original = BORRADOR.split("## Referencias")[0]
    sin_discusion = original.split("## Discusión")[0] + "## Métodos extra\n\n" + "relleno " * 40
    assert len(sin_discusion) >= len(original) * 0.5
    comprobacion = manuscript.is_lossless(original, sin_discusion)
    assert not comprobacion.ok and comprobacion.reason


@pytest.mark.parametrize("alterado", [
    "# T\n\nLa HbA1c bajó mucho.\n\n## S\n\nOtro párrafo.",            # palabra cambiada
    "# T\n\nLa HbA1c bajó.\n\n## S",                                    # párrafo omitido
    "# T\n\nOtro párrafo.\n\n## S\n\nLa HbA1c bajó.",                   # reordenado
    "# T\n\nLa HbA1c bajó.\n\nNuevo párrafo.\n\n## S\n\nOtro párrafo.",  # párrafo añadido
])
def test_cualquier_alteracion_no_es_sin_perdida(alterado):
    assert not manuscript.is_lossless("# T\n\nLa HbA1c bajó.\n\n## S\n\nOtro párrafo.", alterado).ok


def test_el_troceado_no_pierde_un_solo_caracter_y_marca_lo_demasiado_largo():
    texto = ("# A\n\n" + "p1 " * 200 + "\n\n" + "p2 " * 200 + "\n\n# B\n\n" + "x" * 5000 + "\n\n# C\n\ncorto\n")
    chunks = manuscript.split_chunks(texto, 1000)
    assert "".join(c.text for c in chunks) == texto
    assert all(len(c.text) <= 1000 for c in chunks if c.sendable)
    assert any(not c.sendable and len(c.text) > 1000 for c in chunks)


def test_separar_referencias_conserva_lo_que_va_detras():
    antes, despues = manuscript.split_references_section(BORRADOR)
    assert "Lista inventada" not in antes + despues
    assert despues.startswith("## Apéndice A") and "no deben perderse" in despues
    assert antes.endswith("importante para la práctica.")


def test_referencias_al_final_no_dejan_resto():
    assert manuscript.split_references_section("# T\n\ncuerpo\n\n## Referencias\n\n[1] algo")[1] == ""
    assert manuscript.split_references_section("# T\n\ncuerpo")[0] == "# T\n\ncuerpo"


def test_una_cabecera_referencias_sin_almohadilla_tambien_se_retira():
    antes, despues = manuscript.split_references_section("# T\n\ncuerpo\n\nReferencias\nUna inventada (X, 2020)\n")
    assert antes == "# T\n\ncuerpo" and despues == ""


def test_clean_references_section_conserva_el_apendice():
    limpio = formateador.clean_references_section(BORRADOR)
    assert "Lista inventada" not in limpio and "Datos adicionales" in limpio


# ── citation_style: conversión determinista ──────────────────────────────────

@pytest.mark.parametrize("autores, esperado", [
    ("Smith, J., Lee, K.", ["Smith", "Lee"]),
    ("Smith J, Lee K", ["Smith", "Lee"]),
    ("John Smith, Kate Lee", ["Smith", "Lee"]),
    ("J. Smith; K. Lee", ["Smith", "Lee"]),
    ("Smith, J.; Lee, K.", ["Smith", "Lee"]),
    ("Smith and Lee", ["Smith", "Lee"]),
    ("Ruiz M, Pérez A, Gómez L", ["Ruiz", "Pérez", "Gómez"]),
    ("Smith", ["Smith"]),
])
def test_apellidos(autores, esperado):
    assert citation_style.surnames(autores) == esperado


@pytest.mark.parametrize("autores", ["", "Smith, Lee", "Smith, John, Lee, Kate"])
def test_apellidos_ambiguos_no_se_adivinan(autores):
    assert citation_style.surnames(autores) is None


REFS = {"d1": (1, FUENTES[0]), "d2": (2, FUENTES[1])}


@pytest.mark.parametrize("estilo, uno, grupo", [
    ("ieee", "[1]", "[1, 2]"),
    ("vancouver", "(1)", "(1,2)"),
    ("nature", "¹", "¹,²"),
    ("apa", "(Smith & Lee, 2020)", "(Ruiz et al., 2021; Smith & Lee, 2020)"),
    ("chicago", "(Smith and Lee 2020)", "(Ruiz et al. 2021; Smith and Lee 2020)"),
    ("acl", "(Smith and Lee, 2020)", "(Ruiz et al., 2021; Smith and Lee, 2020)"),
    ("none", "[1]", "[1, 2]"),
])
def test_cada_estilo_convierte_sus_citas(estilo, uno, grupo):
    r = citation_style.convert_citation_markers("A [F1]. B [F2, F1].", MAPA, REFS, estilo)
    assert r.text == f"A {uno}. B {grupo}."
    assert r.converted == 2 and r.unresolved == []


def test_una_cita_sin_resolver_se_deja_tal_cual_y_se_informa():
    r = citation_style.convert_citation_markers("Hecho [F9]. Otro [F1].", MAPA, REFS, "ieee")
    assert r.text == "Hecho [F9]. Otro [1]." and r.unresolved == ["F9"]


def test_una_fuente_fuera_de_la_bibliografia_no_inventa_referencia():
    r = citation_style.convert_citation_markers("Hecho [F1, F2].", MAPA, {"d1": REFS["d1"]}, "ieee")
    # #761: el grupo convierte lo resoluble (F1) y deja el marcador solo de lo que no (F2).
    assert r.text == "Hecho [1] [F2]." and r.unresolved == ["F2"]


def test_un_autor_que_es_un_valor_vacio_no_se_cita():
    fuente = dict(FUENTES[0], authors="n/a")
    r = citation_style.convert_citation_markers("X [F1].", MAPA, {"d1": (1, fuente)}, "apa")
    assert r.text == "X [F1]." and r.unresolved == ["F1"]


def test_autor_ilegible_en_estilo_autor_anio_deja_el_marcador():
    fuente = dict(FUENTES[0], authors="Smith, Lee")
    r = citation_style.convert_citation_markers("X [F1].", MAPA, {"d1": (1, fuente)}, "apa")
    assert r.text == "X [F1]." and r.unresolved == ["F1"]


# ── run_formateador: camino determinista (AC1, AC3, AC6, AC7) ────────────────

@pytest.mark.asyncio
@pytest.mark.parametrize("estilo", ["apa", "ieee", "vancouver", "chicago", "nature", "acl"])
async def test_el_texto_sale_integro_en_cada_estilo_y_sin_llamar_al_llm(sin_llm, estilo):
    res = await formateador.run_formateador(_estado(fmt=estilo))
    final = res["formatted_text"]
    for frase in ("# Introducción", "## Métodos", "Se midió a 120 pacientes durante seis meses.",
                  "## Discusión", "Esto es importante para la práctica.",
                  "## Apéndice A", "Datos adicionales que no deben perderse."):
        assert frase in final
    assert "[F1]" not in final and "[F2]" not in final and "Lista inventada" not in final
    assert sin_llm == []
    rep = res["formatter_report"]
    assert rep["path"] == "deterministic" and rep["citations_converted"] == 3
    assert rep["headings_in"] == rep["headings_out"] == 4
    assert rep["paragraphs_in"] == rep["paragraphs_out"] and not rep["fell_back_to_original"]


@pytest.mark.asyncio
async def test_la_bibliografia_va_entre_el_cuerpo_y_el_apendice(sin_llm):
    estado = _estado(fmt="ieee", agent_settings={"redactor": {"output_language": "en"}})
    final = (await formateador.run_formateador(estado))["formatted_text"]
    assert final.index("## Discusión") < final.index("## References") < final.index("## Apéndice A")
    assert final.count("## References") == 1


@pytest.mark.asyncio
async def test_el_numero_del_texto_coincide_con_el_de_la_bibliografia(sin_llm):
    final = (await formateador.run_formateador(_estado(fmt="ieee")))["formatted_text"]
    assert "[1] Smith, J., Lee, K." in final and "[2] Ruiz M" in final
    assert "Otro hallazgo relevante [1, 2]." in final


@pytest.mark.asyncio
async def test_una_fuente_duplicada_por_url_comparte_numero(sin_llm):
    estado = _estado(fmt="ieee", agent_settings={"redactor": {"output_language": "en"}})
    estado["sources"].append(dict(FUENTES[0], doc_id="d3"))
    estado["citation_map"]["F3"] = {"doc_id": "d3"}
    estado["draft_text"] = "# T\n\nUno [F1]. Tres [F3].\n"
    final = (await formateador.run_formateador(estado))["formatted_text"]
    assert "Uno [1]. Tres [1]." in final and "[2]" not in final.split("## References")[0]


@pytest.mark.asyncio
async def test_un_marcador_sin_fuente_se_conserva_y_se_avisa(sin_llm):
    avisos = []
    estado = _estado(draft="# T\n\nDato [F7]. Otro [F1].\n", fmt="ieee")
    estado["_log"] = lambda msg, level="info": avisos.append((level, msg))
    res = await formateador.run_formateador(estado)
    assert "Dato [F7]. Otro [1]." in res["formatted_text"]
    assert res["formatter_report"]["unresolved_markers"] == ["F7"]
    assert any(level == "warning" and "F7" in msg for level, msg in avisos)


@pytest.mark.asyncio
async def test_sin_borrador_no_hace_nada():
    assert (await formateador.run_formateador({"draft_text": ""})) == {"formatted_text": ""}


# ── run_formateador: respaldo con LLM para texto sin marcadores (AC2, AC5) ───

SIN_MARCADORES = ("# Introducción\n\nTexto de la introducción (Smith, 2020).\n\n"
                  "## Discusión\n\nTexto de la discusión que no puede desaparecer.\n")


@pytest.mark.asyncio
async def test_una_salida_del_llm_que_omite_una_seccion_se_descarta_aunque_mida_mas_del_50(monkeypatch):
    async def _recorta(prompt, **kw):
        return "# Introducción\n\nTexto de la introducción (Smith, 2020).\n\n" + "relleno largo " * 30

    monkeypatch.setattr(formateador, "call_llm", _recorta)
    res = await formateador.run_formateador(_estado(draft=SIN_MARCADORES, fmt="ieee"))
    assert "Texto de la discusión que no puede desaparecer." in res["formatted_text"]
    assert "relleno largo" not in res["formatted_text"]
    assert res["formatter_report"]["llm_chunks_discarded"] >= 1


@pytest.mark.asyncio
async def test_una_salida_del_llm_que_solo_cambia_citas_se_acepta(monkeypatch):
    async def _cambia_citas(prompt, **kw):
        marca = "--- SECTION START ---\n"
        trozo = prompt.split(marca)[1].split("\n--- SECTION END ---")[0]
        return trozo.replace("(Smith, 2020)", "[1]")

    monkeypatch.setattr(formateador, "call_llm", _cambia_citas)
    res = await formateador.run_formateador(_estado(draft=SIN_MARCADORES, fmt="ieee"))
    assert "introducción [1]." in res["formatted_text"]
    assert "Texto de la discusión que no puede desaparecer." in res["formatted_text"]
    assert res["formatter_report"]["llm_chunks_accepted"] >= 1
    assert res["formatter_report"]["llm_chunks_discarded"] == 0


@pytest.mark.asyncio
async def test_un_fallo_del_llm_conserva_el_texto(monkeypatch):
    async def _falla(prompt, **kw):
        raise RuntimeError("sin proveedor")

    monkeypatch.setattr(formateador, "call_llm", _falla)
    res = await formateador.run_formateador(_estado(draft=SIN_MARCADORES))
    assert "Texto de la discusión que no puede desaparecer." in res["formatted_text"]
    assert res["formatter_report"]["llm_errors"] >= 1


@pytest.mark.asyncio
async def test_un_manuscrito_mayor_que_la_ventana_no_se_envia_recortado(monkeypatch):
    secciones = [f"## Sección {i}\n\n" + (f"Contenido {i} de la sección. " * 60) + "\n\n" for i in range(8)]
    largo = "# Título\n\n" + "".join(secciones) + "## Parrafo gigante\n\n" + ("palabra " * 1500) + "\n"
    enviados = []

    async def _eco(prompt, **kw):
        trozo = prompt.split("--- SECTION START ---\n")[1].split("\n--- SECTION END ---")[0]
        enviados.append(len(trozo))
        return trozo

    monkeypatch.setattr(formateador, "call_llm", _eco)
    res = await formateador.run_formateador(_estado(draft=largo))
    assert len(largo) > formateador._NUM_CTX * 3                      # no cabría en una sola llamada
    assert enviados and max(enviados) <= formateador._MAX_CHARS_PER_CALL
    for i in range(8):
        assert f"Contenido {i} de la sección." in res["formatted_text"]
    assert ("palabra " * 1500).strip() in res["formatted_text"]       # el párrafo gigante sigue íntegro
    assert res["formatter_report"]["chunks_kept_too_long"] >= 1


@pytest.mark.asyncio
async def test_el_llm_recibe_la_temperatura_del_agente(monkeypatch):
    visto = {}

    async def _eco(prompt, **kw):
        visto.update(kw)
        return prompt.split("--- SECTION START ---\n")[1].split("\n--- SECTION END ---")[0]

    monkeypatch.setattr(formateador, "call_llm", _eco)
    await formateador.run_formateador(_estado(draft=SIN_MARCADORES))
    assert "temperature" in visto and visto["num_ctx"] == formateador._NUM_CTX


# ── #748: citas y referencias duplicadas ─────────────────────────────────────

def test_linea_fuente_con_autor_y_anio_no_recibe_cita_convertida():
    texto = "# T\n\nLa HbA1c bajó [F1].\n\n- **Fuente:** Smith, 2020 [F1]\n- Fuente: Ruiz, 2021 [F2]\n"
    r = citation_style.convert_citation_markers(texto, MAPA, {"d1": (1, FUENTES[0]), "d2": (2, FUENTES[1])}, "apa")
    assert "- **Fuente:** Smith, 2020\n" in r.text
    assert "- Fuente: Ruiz, 2021\n" in r.text
    assert "(Smith" not in r.text.split("La HbA1c")[1].split("\n\n")[1]
    assert "La HbA1c bajó (Smith & Lee, 2020)." in r.text


def test_linea_fuente_sin_autor_y_anio_si_se_convierte():
    r = citation_style.convert_citation_markers("Fuente: [F1]", MAPA, {"d1": (1, FUENTES[0])}, "apa")
    assert r.text == "Fuente: (Smith & Lee, 2020)"


def test_referencias_en_negrita_escritas_por_el_modelo_se_retiran(sin_llm):
    import asyncio
    draft = ("# Intro\n\nTexto [F1].\n\n- **Fuente:** Smith, 2020 [F1]\n\n"
             "**Referencias:**\n\n- (Smith, 2020) (fuente_A.md)\n- (Ruiz, 2021) (fuente_B.md)\n")
    out = asyncio.run(formateador.run_formateador(_estado(draft)))["formatted_text"]
    assert "fuente_A.md" not in out and "**Referencias:**" not in out
    assert out.count("Referencias") == 1 and "## Referencias" in out
    assert "Smith, 2020 (Smith" not in out
