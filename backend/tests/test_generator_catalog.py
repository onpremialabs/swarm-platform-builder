"""SPEC-045 / T33.1: catálogo cerrado del generador (AC1, AC2, AC19)."""
import copy
import inspect
import os

os.environ.setdefault("DEBUG", "true")
os.environ.setdefault("SECRET_KEY", "ci-secret-not-for-prod")

import pytest  # noqa: E402
import yaml  # noqa: E402

from app.platform.generator import CatalogError, get_catalog, load_catalog  # noqa: E402
from app.platform.generator.catalog import CATALOG_PATH  # noqa: E402
from app.platform.projects import loader  # noqa: E402

BASE = yaml.safe_load(CATALOG_PATH.read_text(encoding="utf-8"))
EQUIPO_PAPERS = ("investigador", "redactor", "revisor", "formateador", "publicador")


def _cargar(tmp_path, cambio):
    datos = copy.deepcopy(BASE)
    cambio(datos)
    ruta = tmp_path / "catalog.yaml"
    ruta.write_text(yaml.safe_dump(datos, allow_unicode=True), encoding="utf-8")
    return load_catalog(ruta)


def _por_id(datos, seccion, ident):
    return next(e for e in datos[seccion] if e["id"] == ident)


# ── AC2: lo que trae la v1 ──────────────────────────────────────────────────

def test_la_v1_trae_los_arquetipos_y_controles():
    catalogo = get_catalog()
    assert catalogo.version == 1
    assert {"recuperador", "redactor", "revisor"} <= set(catalogo.archetypes)
    assert {"human_approval", "review_loop", "source_abstention", "scientific_gate"} <= set(catalogo.controls)


def test_cada_arquetipo_declara_entradas_salidas_capacidades_y_funcion():
    for arquetipo in get_catalog().archetypes.values():
        assert arquetipo.description and arquetipo.capabilities and arquetipo.reads and arquetipo.writes
        modulo, _, atributo = arquetipo.runner.partition(":")
        assert modulo.startswith("app.") and atributo


def test_la_aprobacion_humana_es_obligatoria_siempre_y_la_compuerta_nunca_sola():
    controles = get_catalog().controls
    assert all(controles["human_approval"].mandatory_at(r) for r in ("low", "medium", "high"))
    assert [controles["review_loop"].mandatory_at(r) for r in ("low", "medium", "high")] == [False, True, True]
    assert not any(controles["scientific_gate"].mandatory_at(r) for r in ("low", "medium", "high"))


# ── AC19: el equipo de papers ───────────────────────────────────────────────

def test_el_equipo_de_papers_son_los_cinco_agentes_de_su_plantilla():
    equipo = get_catalog().teams["paper_cientifico"]
    assert equipo.agents == EQUIPO_PAPERS
    assert "publicador" in equipo.required_agents
    assert "scientific_gate" in equipo.controls and "human_approval" in equipo.controls

    plantilla = loader.load(equipo.template)
    assert plantilla.graph.sequence == EQUIPO_PAPERS
    assert plantilla.gate is not None
    bucle = plantilla.graph.loops[0]
    assert (bucle.reviewer, bucle.on_reject) == ("revisor", "redactor")
    assert (bucle.threshold, bucle.max_loops, bucle.on_exhausted) == (80, 3, "stop")
    for agente in plantilla.agents:
        assert inspect.iscoroutinefunction(agente.resolve())


def test_los_valores_por_defecto_del_bucle_son_los_del_equipo_de_papers():
    parametros = get_catalog().controls["review_loop"].params
    bucle = loader.load("paper-cientifico").graph.loops[0]
    assert parametros["threshold"].default == bucle.threshold
    assert parametros["max_loops"].default == bucle.max_loops


# ── AC1: una referencia que no existe impide la carga y se nombra ───────────

@pytest.mark.parametrize("cambio,mensaje", [
    (lambda d: _por_id(d, "archetypes", "redactor").update(capabilities=["telepatia"]),
     "redactor.*capacidad 'telepatia' no existe"),
    (lambda d: _por_id(d, "archetypes", "redactor").update(runner="app.no.existe:nada"),
     "redactor.*'app.no.existe:nada' no existe"),
    (lambda d: _por_id(d, "archetypes", "redactor").update(runner="app.platform.llm:no_hay"),
     "'app.platform.llm:no_hay' no existe"),
    (lambda d: _por_id(d, "archetypes", "redactor").update(runner="sin_dos_puntos"), "modulo:atributo"),
    (lambda d: _por_id(d, "archetypes", "redactor").update(writes=["inventada"]),
     "'inventada' no es una clave del estado"),
    (lambda d: _por_id(d, "archetypes", "redactor").update(herramientas=["shell"]),
     "claves que no se reconocen: herramientas"),
    (lambda d: _por_id(d, "archetypes", "redactor").pop("runner"), "faltan runner"),
    (lambda d: d["archetypes"].append(dict(d["archetypes"][0])), "declarado dos veces"),
    (lambda d: _por_id(d, "teams", "paper_cientifico").update(template="no-existe"),
     "plantilla 'no-existe' no se puede cargar"),
    (lambda d: _por_id(d, "teams", "paper_cientifico")["agents"].append("fantasma"),
     "no declara el agente 'fantasma'"),
    (lambda d: _por_id(d, "teams", "paper_cientifico").update(required_agents=["otro"]),
     "'otro' es obligatorio pero no está"),
    (lambda d: _por_id(d, "teams", "paper_cientifico")["controls"].append("magia"),
     "el control 'magia' no existe"),
    (lambda d: _por_id(d, "controls", "review_loop").update(requires_archetype="juez"),
     "el arquetipo 'juez' no existe"),
    (lambda d: _por_id(d, "controls", "scientific_gate").update(requires_team="otro"),
     "el equipo 'otro' no existe"),
    (lambda d: _por_id(d, "controls", "human_approval").update(mandatory_from="a veces"), "mandatory_from"),
    (lambda d: _por_id(d, "controls", "review_loop")["params"]["threshold"].update(default=99),
     "min <= default <= max"),
    (lambda d: _por_id(d, "controls", "review_loop")["params"]["max_loops"].update(max="3"), "enteros"),
    (lambda d: d.update(version=2), "no soportada"),
    (lambda d: d.update(extra=[]), "Secciones que no se reconocen"),
    (lambda d: d.update(controls=[]), "'controls' debe ser una lista no vacía"),
])
def test_un_catalogo_roto_no_carga_y_dice_por_que(tmp_path, cambio, mensaje):
    with pytest.raises(CatalogError, match=mensaje):
        _cargar(tmp_path, cambio)


def test_sin_cambios_la_copia_carga(tmp_path):
    assert _cargar(tmp_path, lambda d: None) == get_catalog()


def test_la_aplicacion_carga_el_catalogo_al_arrancar():
    from app import main

    assert "get_catalog()" in inspect.getsource(main.lifespan)
