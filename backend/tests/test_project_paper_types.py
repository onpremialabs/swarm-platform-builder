"""Bloque `paper_types:` de template.yaml (SPEC-046 / T34.1: AC1, AC3 y la parte de plantilla de AC12)."""
import copy
import sys
from dataclasses import replace
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.platform.projects import loader  # noqa: E402
from tests.test_project_template import _escribir_proyecto, _plantilla_minima  # noqa: E402

PAPER = loader.PROJECTS_ROOT / "paper-cientifico"

_GATE = {"structure": {
    "sections": ["introduction", "references"],
    "titles": {
        "es": {"introduction": ["Introducción"], "references": ["Referencias"]},
        "en": {"introduction": ["Introduction"], "references": ["References"]},
    },
}}


def _tipo():
    return {
        "id": "proposal",
        "name": "Propuesta",
        "sections": [
            {"id": "problem", "titles": {"es": ["Problema"], "en": ["Problem"]},
             "origin": "literature"},
            {"id": "evidence", "titles": {"es": ["Evidencia"], "en": ["Evidence"]},
             "origin": "author", "optional": True},
            {"id": "design", "titles": {"es": ["Diseño"], "en": ["Design"]}, "origin": "author"},
        ],
        "forbidden_sections": [
            {"id": "results", "titles": {"es": ["Resultados"], "en": ["Results"]}},
        ],
        "subqueries": [{"section": "problem", "question": "¿Qué problema hay en: {titulo}?"}],
        "writer_instructions": "Escribe una propuesta.",
        "review_criteria": ["Coherencia del diseño."],
    }


def _bloque():
    return {"default": "empirical", "types": [{"id": "empirical", "name": "IMRaD"}, _tipo()]}


def _cargar(tmp_path, bloque, **extra):
    plantilla = _plantilla_minima()
    plantilla["gate"] = copy.deepcopy(_GATE)
    plantilla["paper_types"] = bloque
    plantilla.update(extra)
    return loader.load_from(_escribir_proyecto(tmp_path, plantilla))


def _falla(tmp_path, bloque, fragmento, **extra):
    with pytest.raises(loader.TemplateError, match=fragmento):
        _cargar(tmp_path, bloque, **extra)


# ── AC1: un bloque válido ───────────────────────────────────────────────────

def test_cada_tipo_carga_todo_lo_que_declara(tmp_path):
    tipos = _cargar(tmp_path, _bloque()).paper_types

    assert tipos.default == "empirical"
    assert [t.id for t in tipos.types] == ["empirical", "proposal"]
    tipo = tipos.get("proposal")
    assert tipo.name == "Propuesta"
    assert [(s.id, s.origin, s.optional) for s in tipo.sections] == [
        ("problem", "literature", False), ("evidence", "author", True), ("design", "author", False),
    ]
    assert tipo.sections[0].titles == {"es": ("Problema",), "en": ("Problem",)}
    assert [f.id for f in tipo.forbidden_sections] == ["results"]
    assert [(q.section, q.question) for q in tipo.subqueries] == [
        ("problem", "¿Qué problema hay en: {titulo}?"),
    ]
    assert tipo.writer_instructions == "Escribe una propuesta."
    assert tipo.review_criteria == ("Coherencia del diseño.",)
    assert tipo.min_sources is None


def test_el_tipo_por_defecto_solo_tiene_id_y_nombre(tmp_path):
    tipos = _cargar(tmp_path, _bloque()).paper_types

    defecto = tipos.get()
    assert (defecto.id, defecto.name) == ("empirical", "IMRaD")
    assert defecto.sections == () and defecto.subqueries == ()
    assert defecto.min_sources is None


def test_un_tipo_puede_no_prohibir_ninguna_seccion(tmp_path):
    bloque = _bloque()
    bloque["types"][1]["forbidden_sections"] = []

    assert _cargar(tmp_path, bloque).paper_types.get("proposal").forbidden_sections == ()


def test_un_tipo_no_declarado_es_key_error(tmp_path):
    with pytest.raises(KeyError):
        _cargar(tmp_path, _bloque()).paper_types.get("review")


# ── AC1: errores al cargar ──────────────────────────────────────────────────

@pytest.mark.parametrize("campo", [
    "id", "name", "sections", "forbidden_sections", "subqueries",
    "writer_instructions", "review_criteria",
])
def test_un_campo_que_falta_en_un_tipo_es_error(tmp_path, campo):
    bloque = _bloque()
    del bloque["types"][1][campo]

    _falla(tmp_path, bloque, campo)


@pytest.mark.parametrize("campo", ["id", "titles", "origin"])
def test_un_campo_que_falta_en_una_seccion_es_error(tmp_path, campo):
    bloque = _bloque()
    del bloque["types"][1]["sections"][0][campo]

    _falla(tmp_path, bloque, campo)


@pytest.mark.parametrize("idioma", ["es", "en"])
def test_los_titulos_en_es_y_en_son_obligatorios(tmp_path, idioma):
    bloque = _bloque()
    del bloque["types"][1]["sections"][0]["titles"][idioma]

    _falla(tmp_path, bloque, idioma)


@pytest.mark.parametrize("campo", ["id", "name"])
def test_un_campo_que_falta_en_el_tipo_por_defecto_es_error(tmp_path, campo):
    bloque = _bloque()
    del bloque["types"][0][campo]

    _falla(tmp_path, bloque, campo)


@pytest.mark.parametrize("campo", ["default", "types"])
def test_un_campo_que_falta_en_el_bloque_es_error(tmp_path, campo):
    bloque = _bloque()
    del bloque[campo]

    _falla(tmp_path, bloque, campo)


def test_una_seccion_repetida_es_error(tmp_path):
    bloque = _bloque()
    secciones = bloque["types"][1]["sections"]
    secciones.append(copy.deepcopy(secciones[0]))

    _falla(tmp_path, bloque, "'problem' está repetida")


def test_un_titulo_repetido_entre_secciones_es_error(tmp_path):
    bloque = _bloque()
    # Sin acentos ni mayúsculas, como compara la compuerta.
    bloque["types"][1]["sections"][2]["titles"]["es"] = ["PROBLEMA"]

    _falla(tmp_path, bloque, "está repetida")


def test_una_seccion_no_puede_estar_declarada_y_prohibida(tmp_path):
    bloque = _bloque()
    bloque["types"][1]["forbidden_sections"][0]["titles"]["en"] = ["Design"]

    _falla(tmp_path, bloque, "está repetida")


def test_un_tipo_por_defecto_inexistente_es_error(tmp_path):
    bloque = _bloque()
    bloque["default"] = "review"
    bloque["types"] = [_tipo()]

    _falla(tmp_path, bloque, "tipo que no existe: 'review'")


@pytest.mark.parametrize("campo", [
    "sections", "forbidden_sections", "subqueries", "writer_instructions",
    "review_criteria", "min_sources",
])
def test_un_tipo_por_defecto_que_declare_algo_mas_es_error(tmp_path, campo):
    bloque = _bloque()
    bloque["types"][0][campo] = _tipo().get(campo, 2)

    _falla(tmp_path, bloque, "el tipo por defecto solo declara")


def _cambiar(ruta, valor):
    bloque = _bloque()
    destino = bloque
    for paso in ruta[:-1]:
        destino = destino[paso]
    destino[ruta[-1]] = valor
    return bloque


@pytest.mark.parametrize("ruta, valor, fragmento", [
    (("types", 1, "id"), "empirical", "declarado dos veces"),
    (("types", 1, "id"), "Mi Tipo", "identificador"),
    (("types", 1, "name"), "  ", "texto no vacío"),
    (("types", 1, "sections"), [], "lista no vacía"),
    (("types", 1, "sections", 0, "origin"), "model", "origin"),
    (("types", 1, "sections", 0, "optional"), "sí", "true o false"),
    (("types", 1, "sections", 1, "measurements"), "sí", "true o false"),
    (("types", 1, "sections", 2, "measurements"), True, "solo puede ir en una sección opcional"),
    (("types", 1, "sections", 0, "measurements"), True, "solo puede ir en una sección opcional"),
    (("types", 1, "sections", 0, "titles", "es"), [], "lista no vacía"),
    (("types", 1, "sections", 0, "titles", "es"), ["123"], "título no válido"),
    (("types", 1, "sections", 0, "titulos"), {}, "no se reconocen"),
    (("types", 1, "forbidden_sections"), None, "debe ser una lista"),
    (("types", 1, "subqueries"), [], "lista no vacía"),
    (("types", 1, "subqueries", 0, "section"), "design", "origen 'literature'"),
    (("types", 1, "subqueries", 0, "section"), "results", "origen 'literature'"),
    (("types", 1, "subqueries", 0, "question"), "sin marcador", "titulo"),
    (("types", 1, "subqueries", 0, "question"), "{titulo} y {otro}", "titulo"),
    (("types", 1, "subqueries", 0, "question"), "{titulo} {", "titulo"),
    (("types", 1, "writer_instructions"), "", "texto no vacío"),
    (("types", 1, "review_criteria"), [], "lista no vacía"),
    (("types", 1, "min_sources"), 0, "entero >= 1"),
    (("types", 1, "min_sources"), True, "entero >= 1"),
    (("types", 1, "min_sources"), "3", "entero >= 1"),
    (("types",), [], "lista no vacía"),
    (("extra",), 1, "no se reconocen"),
])
def test_valores_invalidos_fallan_al_cargar(tmp_path, ruta, valor, fragmento):
    _falla(tmp_path, _cambiar(ruta, valor), fragmento)


def test_solo_una_seccion_recibe_las_tablas_de_mediciones(tmp_path):
    """T34.8: la sección de mediciones es opcional, de origen 'author' y única por tipo."""
    bloque = _bloque()
    seccion = bloque["types"][1]["sections"][1]
    seccion["measurements"] = True
    (tmp_path / "ok").mkdir()
    declarado = _cargar(tmp_path / "ok", bloque).paper_types.get("proposal")
    assert [s.id for s in declarado.sections if s.measurements] == ["evidence"]
    bloque["types"][1]["sections"].insert(2, {
        "id": "more", "titles": {"es": ["Más"], "en": ["More"]}, "origin": "author",
        "optional": True, "measurements": True})
    _falla(tmp_path, bloque, "solo una sección puede recibir")


def test_cada_seccion_de_literatura_necesita_sub_pregunta(tmp_path):
    bloque = _bloque()
    bloque["types"][1]["sections"][2]["origin"] = "literature"

    _falla(tmp_path, bloque, "falta una sub-pregunta para design")


@pytest.mark.parametrize("gate", [None, {}])
def test_sin_estructura_en_la_compuerta_no_hay_tipos(tmp_path, gate):
    plantilla = _plantilla_minima()
    plantilla["paper_types"] = _bloque()
    if gate is not None:
        plantilla["gate"] = gate

    with pytest.raises(loader.TemplateError, match="gate.structure"):
        loader.load_from(_escribir_proyecto(tmp_path, plantilla))


# ── AC12 (parte de plantilla): el mínimo de fuentes sale de la plantilla ────

def test_el_minimo_del_tipo_manda_sobre_el_del_proyecto(tmp_path):
    bloque = _bloque()
    bloque["types"][1]["min_sources"] = 7
    paquete = _cargar(tmp_path, bloque, research={"min_sources": 4})

    assert paquete.min_sources_for("proposal") == 7
    assert paquete.min_sources_for("empirical") == 4
    assert paquete.min_sources_for() == 4
    # El del proyecto no se toca.
    assert paquete.research.min_sources == 4


def test_sin_minimo_en_el_tipo_vale_el_del_proyecto(tmp_path):
    paquete = _cargar(tmp_path, _bloque(), research={"min_sources": 5})

    assert paquete.min_sources_for("proposal") == 5
    with pytest.raises(KeyError):
        paquete.min_sources_for("review")


# ── AC3: sin tipo, nada cambia ──────────────────────────────────────────────

def test_sin_bloque_no_hay_tipos(tmp_path):
    paquete = loader.load_from(_escribir_proyecto(tmp_path, _plantilla_minima()))

    assert paquete.paper_types is None
    assert paquete.min_sources_for() == paquete.research.min_sources
    with pytest.raises(KeyError):
        paquete.min_sources_for("proposal")


def test_publicaciones_no_declara_tipos():
    assert loader.load_from(loader.PROJECTS_ROOT / "publicaciones").paper_types is None


def test_declarar_tipos_no_cambia_nada_mas_del_proyecto_paper(tmp_path):
    """El paquete con y sin el bloque es el mismo salvo por `paper_types`."""
    datos = yaml.safe_load((PAPER / loader.PLANTILLA).read_text(encoding="utf-8"))
    con = loader.load_from(PAPER)
    del datos["paper_types"]
    copia = tmp_path / "paper"
    copia.mkdir()
    for origen in PAPER.rglob("*"):
        destino = copia / origen.relative_to(PAPER)
        if origen.is_dir():
            destino.mkdir(exist_ok=True)
        else:
            destino.write_bytes(origen.read_bytes())
    (copia / loader.PLANTILLA).write_text(
        yaml.safe_dump(datos, allow_unicode=True, sort_keys=False), encoding="utf-8",
    )
    sin = loader.load_from(copia)

    for campo in ("graph", "gate", "research", "flow_rules", "planner", "approval",
                  "reporting_guides"):
        assert getattr(replace(con, paper_types=None), campo) == getattr(sin, campo), campo


# ── El proyecto «Paper científico» declara los tres tipos de la spec ────────

@pytest.mark.parametrize("tipo, secciones, opcional", [
    ("design_proposal",
     ["abstract", "problem", "related_work", "preliminary_evidence", "proposed_design",
      "validation_plan", "risks_limitations", "references"],
     "preliminary_evidence"),
    ("system_description",
     ["abstract", "motivation", "related_work", "architecture", "implementation_status",
      "illustrative_evaluation", "limitations", "availability", "references"],
     "illustrative_evaluation"),
])
def test_el_proyecto_paper_declara_los_tipos_nuevos(tipo, secciones, opcional):
    declarado = loader.load("paper-cientifico").paper_types.get(tipo)

    assert [s.id for s in declarado.sections] == secciones
    assert [s.id for s in declarado.sections if s.optional] == [opcional]
    assert [f.titles for f in declarado.forbidden_sections] == [
        {"es": ("Resultados",), "en": ("Results",)},
    ]
    assert {q.section for q in declarado.subqueries} == {
        s.id for s in declarado.sections if s.origin == "literature"
    }


def test_el_tipo_por_defecto_del_proyecto_paper_es_el_empirico():
    paquete = loader.load("paper-cientifico")

    assert paquete.paper_types.default == "empirical"
    assert paquete.gate.sections == (
        "introduction", "methods", "results", "discussion", "references",
    )
