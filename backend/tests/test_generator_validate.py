"""SPEC-045 / T33.5 (#796): validador del diseño, nivel de riesgo y mínimos (AC8, AC10, AC11, AC19)."""
import asyncio
import copy
import inspect
import itertools
import os
import uuid

os.environ.setdefault("DEBUG", "true")
os.environ.setdefault("SECRET_KEY", "ci-secret-not-for-prod")

import pytest  # noqa: E402
import yaml  # noqa: E402
from fastapi import HTTPException  # noqa: E402

from app.platform.generator import CatalogError, get_catalog, load_catalog  # noqa: E402
from app.platform.generator import design as design_module, minimums, risk, validate  # noqa: E402
from app.platform.generator.catalog import CATALOG_PATH  # noqa: E402
from app.platform.generator.design import ProjectDesign  # noqa: E402
from app.platform.generator.validate import add_mandatory_controls, validate_design  # noqa: E402
from app.platform.projects import generated, loader  # noqa: E402

NIVELES = ("low", "medium", "high")
GENERICO = "app.modules.agents.adapters.generic:run_generic_agent"
EQUIPO = ("investigador", "redactor", "revisor", "formateador", "publicador")


def _respuestas(afecta=False, datos=False, fuera=False):
    return {"affects_people": afecta, "personal_data": datos, "external_publication": fuera}


BAJO, MEDIO, ALTO = _respuestas(), _respuestas(datos=True), _respuestas(afecta=True)


def _agente(ident, nombre=None):
    return {"id": ident, "name": nombre or ident, "description": "Hace su parte.",
            "instructions": "Trabaja con cuidado."}


def _diseno(agentes=("recuperador", "redactor", "revisor"),
            controles=("human_approval", "review_loop", "source_abstention"), equipo=None):
    datos = {
        "name": "Revisión de contratos",
        "description": "Revisa contratos y señala riesgos.",
        "agents": [_agente(a) for a in agentes],
        "controls": [{"id": c} for c in controles],
    }
    if equipo:
        datos["team"] = equipo
    return datos


def _papers(agentes=EQUIPO,
            controles=("human_approval", "review_loop", "source_abstention", "scientific_gate")):
    return _diseno(agentes, controles, equipo="paper_cientifico")


def _control(diseno, ident):
    return next(c for c in diseno["controls"] if c["id"] == ident)


def _codigos(diseno, respuestas=ALTO, **kw):
    resultado = validate_design(diseno, respuestas, **kw)
    assert not resultado.valid and resultado.design is None
    return {(i.code, i.subject) for i in resultado.issues}


# ── AC11: el riesgo sale de reglas ──────────────────────────────────────────

@pytest.mark.parametrize("afecta,datos,fuera", list(itertools.product([False, True], repeat=3)))
def test_el_nivel_de_riesgo_en_todas_las_combinaciones(afecta, datos, fuera):
    esperado = "high" if afecta else "medium" if (datos or fuera) else "low"
    assert risk.compute_level(_respuestas(afecta, datos, fuera)) == esperado


@pytest.mark.parametrize("respuestas", [
    {}, None, {"affects_people": True}, {**BAJO, "personal_data": "no"},
    {**BAJO, "personal_data": 0}, {**BAJO, "otra": False},
])
def test_sin_las_tres_respuestas_no_hay_nivel_ni_diseno_valido(respuestas):
    with pytest.raises(risk.RiskError):
        risk.compute_level(respuestas)
    assert ("invalid_risk_answers", "risk") in _codigos(_diseno(), respuestas)


def test_la_persona_puede_subir_el_nivel():
    evaluacion = risk.assess(BAJO, "high")
    assert (evaluacion.computed, evaluacion.level) == ("low", "high")


@pytest.mark.parametrize("respuestas,pedido", [(MEDIO, "low"), (ALTO, "low"), (ALTO, "medium")])
def test_la_persona_no_puede_bajar_el_nivel(respuestas, pedido):
    with pytest.raises(risk.RiskError) as error:
        risk.assess(respuestas, pedido)
    assert error.value.code == "risk_lowered"
    resultado = validate_design(_diseno(), respuestas, pedido)
    assert not resultado.valid and "risk_lowered" in resultado.codes()
    assert resultado.risk.level == risk.compute_level(respuestas)


def test_un_nivel_inventado_se_rechaza():
    assert ("unknown_risk_level", "risk") in _codigos(_diseno(), BAJO, requested_risk="ninguno")


def test_subir_el_nivel_exige_sus_controles():
    sencillo = _diseno(["redactor"], ["human_approval"])
    assert validate_design(sencillo, BAJO).valid
    assert ("missing_control", "review_loop") in _codigos(sencillo, BAJO, requested_risk="medium")


@pytest.mark.parametrize("respuestas,obligatorios", [
    (BAJO, {"human_approval"}),
    (MEDIO, {"human_approval", "review_loop"}),
    (ALTO, {"human_approval", "review_loop", "source_abstention"}),
])
def test_cada_nivel_tiene_sus_controles_y_se_anaden_solos(respuestas, obligatorios):
    # Sin revisor en el diseño bajo: con revisor, su bucle va siempre.
    agentes = ["recuperador", "redactor"] + ([] if respuestas is BAJO else ["revisor"])
    vacio = ProjectDesign.model_validate(_diseno(agentes, []))
    completo = add_mandatory_controls(vacio, risk.compute_level(respuestas))
    assert {c.id for c in completo.controls} == obligatorios
    resultado = validate_design(completo.model_dump(), respuestas)
    assert resultado.valid, resultado.issues
    assert set(resultado.required_controls) == obligatorios
    assert all(resultado.required_controls.values())      # cada uno con su motivo


# ── AC8: una prueba por regla ───────────────────────────────────────────────

@pytest.mark.parametrize("nivel", [BAJO, MEDIO, ALTO])
def test_un_diseno_correcto_es_valido_y_resuelve_los_parametros(nivel):
    resultado = validate_design(_diseno(), nivel)
    assert resultado.valid and not resultado.issues
    parametros = {c.id: c.params for c in resultado.design.controls}
    assert parametros["review_loop"] == {"threshold": 80, "max_loops": 3}
    assert parametros["source_abstention"] == {"min_sources": 3}


@pytest.mark.parametrize("cambio,codigo,sujeto", [
    (lambda d: d["agents"].append(_agente("traductor")), "unknown_agent", "traductor"),
    (lambda d: d["controls"].append({"id": "antivirus"}), "unknown_control", "antivirus"),
    (lambda d: d.update(team="legal"), "unknown_team", "legal"),
    (lambda d: d["controls"].append({"id": "human_approval"}), "duplicate_control", "human_approval"),
    (lambda d: d["controls"].append({"id": "scientific_gate"}), "control_not_applicable", "scientific_gate"),
    (lambda d: d.update(agents=[]), "agent_count", "agents"),
    (lambda d: d.update(agents=[_agente("redactor", f"r{i}") for i in range(7)]), "agent_count", "agents"),
    (lambda d: d["agents"].append(_agente("redactor")), "duplicate_agent_name", "redactor"),
    (lambda d: d["agents"][1].update(name="../redactor"), "invalid_agent_name", "../redactor"),
    (lambda d: d.update(agents=[_agente(a) for a in ("recuperador", "revisor", "redactor")]),
     "wrong_order", "revisor"),
    (lambda d: d.update(agents=[_agente(a) for a in ("recuperador", "revisor")]),
     "missing_dependency", "revisor"),
    (lambda d: d.update(agents=[_agente(a) for a in ("redactor", "recuperador", "revisor")]),
     "wrong_order", "redactor"),
    (lambda d: d["agents"].append(_agente("revisor", "segundo")), "too_many_reviewers", "revisor"),
    (lambda d: d["agents"].append(_agente("redactor", "retoque")), "unreviewed_output", "revisor"),
    (lambda d: _control(d, "review_loop").update(params={"max_loops": 4}),
     "param_out_of_bounds", "review_loop.max_loops"),
    (lambda d: _control(d, "review_loop").update(params={"max_loops": 0}),
     "param_out_of_bounds", "review_loop.max_loops"),
    (lambda d: _control(d, "review_loop").update(params={"threshold": 0}),
     "param_out_of_bounds", "review_loop.threshold"),
    (lambda d: _control(d, "source_abstention").update(params={"min_sources": 11}),
     "param_out_of_bounds", "source_abstention.min_sources"),
    (lambda d: _control(d, "human_approval").update(params={"auto": 1}),
     "unknown_param", "human_approval.auto"),
    (lambda d: d["controls"].remove({"id": "human_approval"}), "missing_control", "human_approval"),
    (lambda d: d["controls"].remove({"id": "review_loop"}), "missing_control", "review_loop"),
    (lambda d: d["controls"].remove({"id": "source_abstention"}), "missing_control", "source_abstention"),
    # Quitar el agente no libra del control obligatorio.
    (lambda d: d["agents"].pop(2), "missing_required_agent", "revisor"),
    (lambda d: d["agents"].pop(0), "missing_required_agent", "recuperador"),
])
def test_cada_regla_incumplida_dice_su_motivo(cambio, codigo, sujeto):
    diseno = _diseno()
    cambio(diseno)
    resultado = validate_design(diseno, ALTO)
    assert not resultado.valid
    problema = next(i for i in resultado.issues if (i.code, i.subject) == (codigo, sujeto))
    assert problema.message
    assert resultado.as_dict()["valid"] is False


def test_un_control_opcional_sin_su_agente_no_aplica():
    diseno = _diseno(["redactor"], ["human_approval", "source_abstention"])
    assert ("control_not_applicable", "source_abstention") in _codigos(diseno, BAJO)


def test_se_listan_todos_los_motivos_a_la_vez():
    diseno = _diseno(["traductor"], ["antivirus"])
    codigos = {c for c, _ in _codigos(diseno)}
    assert {"unknown_agent", "unknown_control", "missing_control", "missing_required_agent"} <= codigos


def test_seis_agentes_son_el_maximo():
    seis = [_agente("redactor", f"redactor_{i}") for i in range(6)]
    assert validate_design({**_diseno([], ["human_approval"]), "agents": seis}, BAJO).valid


@pytest.mark.parametrize("modulo", [validate, risk, minimums, design_module])
def test_la_validacion_no_usa_un_modelo(modulo):
    fuente = inspect.getsource(modulo)
    assert "app.platform.llm" not in fuente and "call_llm" not in fuente


# ── AC10: mínimos ───────────────────────────────────────────────────────────

@pytest.mark.parametrize("donde,campo", [
    (lambda d: d, "entrypoint"),
    (lambda d: d, "risk_level"),
    (lambda d: d["agents"][0], "entrypoint"),
    (lambda d: d["agents"][0], "tools"),
    (lambda d: d["agents"][0], "rag_collection"),
    (lambda d: d["agents"][0], "requires"),
    (lambda d: d["controls"][0], "enabled"),
])
def test_un_campo_no_previsto_invalida_el_diseno(donde, campo):
    diseno = _diseno()
    donde(diseno)[campo] = "x"
    assert any(c == "unknown_field" and s.endswith(campo) for c, s in _codigos(diseno))


@pytest.mark.parametrize("basura", [None, [], "diseño", {}, {"agents": "todos"}])
def test_algo_que_no_es_un_diseno_no_es_valido(basura):
    assert "invalid_field" in {c for c, _ in _codigos(basura)}


@pytest.mark.parametrize("nivel", NIVELES)
@pytest.mark.parametrize("diseno", [_diseno(), _papers()], ids=["arquetipos", "papers"])
def test_ningun_diseno_valido_va_sin_aprobacion_humana(diseno, nivel):
    sin = copy.deepcopy(diseno)
    sin["controls"] = [c for c in sin["controls"] if c["id"] != "human_approval"]
    assert ("missing_control", "human_approval") in _codigos(sin, BAJO, requested_risk=nivel)


@pytest.mark.parametrize("cambio,mensaje", [
    (lambda c: c["controls"][0].update(mandatory_from="never"), "obligatorio siempre"),
    (lambda c: c.update(controls=[x for x in c["controls"] if x["id"] != "human_approval"])
     or c["teams"][0]["controls"].remove("human_approval"), "obligatorio siempre"),
    (lambda c: c["controls"][1]["params"]["max_loops"].update(max=10), "entre 1 y 3"),
    (lambda c: c["archetypes"][0]["capabilities"].append("search"), "no puede tener la capacidad search"),
    (lambda c: c["archetypes"][0]["capabilities"].append("literature"), "capacidad literature"),
    (lambda c: c["teams"][0]["control_agents"].update(review_loop=["fantasma"]), "no está en 'agents'"),
    (lambda c: c["teams"][0]["control_agents"].update(magia=["redactor"]), "no tiene el control"),
])
def test_un_catalogo_que_relaje_los_minimos_no_carga(tmp_path, cambio, mensaje):
    datos = yaml.safe_load(CATALOG_PATH.read_text(encoding="utf-8"))
    cambio(datos)
    ruta = tmp_path / "catalog.yaml"
    ruta.write_text(yaml.safe_dump(datos, allow_unicode=True), encoding="utf-8")
    with pytest.raises(CatalogError, match=mensaje):
        load_catalog(ruta)


def _plantilla(requiere=("llm",), vueltas=None, compuerta=False):
    plantilla = {
        "version": 1,
        "name": "Informe",
        "agents": [{"name": n, "entrypoint": GENERICO, "requires": list(requiere)}
                   for n in ("redactor", "revisor")],
        "graph": {"sequence": ["redactor", "revisor"]},
    }
    if vueltas is not None:
        plantilla["graph"]["review_loops"] = [
            {"reviewer": "revisor", "on_reject": "redactor", "max_loops": vueltas}]
    if compuerta:
        plantilla["gate"] = loader._leer_yaml(
            loader.PROJECTS_ROOT / "paper-cientifico" / loader.PLANTILLA)["gate"]
        plantilla["gate"]["responsible"] = {}
    return plantilla


PERFILES = {"redactor": "Escribe.\n", "revisor": "Revisa.\n"}


@pytest.mark.parametrize("plantilla,motivo", [
    (_plantilla(requiere=["llm", "search"]), "search"),
    (_plantilla(requiere=["scrape"]), "scrape"),
    (_plantilla(requiere=["literature"]), "literature"),
    (_plantilla(vueltas=4), "4 vueltas"),
    (_plantilla(vueltas=0), "0 vueltas"),
])
def test_una_plantilla_generada_sin_los_minimos_no_se_puede_usar(plantilla, motivo):
    with pytest.raises(generated.GeneratedTemplateError, match=motivo):
        generated.build(uuid.uuid4(), plantilla, PERFILES)


@pytest.mark.parametrize("plantilla", [
    _plantilla(vueltas=3),
    _plantilla(requiere=["llm", "literature"], compuerta=True),
], ids=["tres-vueltas", "literatura-con-compuerta"])
def test_una_plantilla_generada_que_los_cumple_se_carga(plantilla):
    assert generated.build(uuid.uuid4(), plantilla, PERFILES).generated


@pytest.mark.parametrize("compuerta,permitido", [(False, False), (True, True)])
def test_solo_con_compuerta_busca_literatura_un_proyecto_generado(compuerta, permitido):
    paquete = generated.build(uuid.uuid4(), _plantilla(compuerta=compuerta), PERFILES)
    assert minimums.literature_allowed(paquete) is permitido
    assert minimums.literature_allowed(loader.load("alejandria-magazine"))


def test_la_api_de_busqueda_no_sale_a_internet_desde_un_proyecto_generado(monkeypatch):
    from app.platform import library_discovery
    from app.platform.project_context import ProjectContext
    from app.routers import agents as router

    paquete = generated.build(uuid.uuid4(), _plantilla(), PERFILES)

    async def slug(*_):
        return paquete.slug

    async def no_debe_llamarse(*_, **__):
        raise AssertionError("salió a internet")

    monkeypatch.setattr(router, "slug_for_project", slug)
    monkeypatch.setattr(library_discovery, "is_enabled", lambda: True)
    monkeypatch.setattr(library_discovery, "discover_and_store", no_debe_llamarse)
    proyecto = ProjectContext(project_id=uuid.uuid4())

    config = asyncio.run(router.library_search_config(token_data={}, project=proyecto, session=None))
    assert config["sources"] == []
    for fuentes in (None, ["openalex"]):
        with pytest.raises(HTTPException) as error:
            asyncio.run(router.search_library_literature(
                router.LibrarySearch(query="contratos", sources=fuentes),
                token_data={"user_id": str(uuid.uuid4())}, project=proyecto, session=None))
        assert error.value.status_code == 422


# ── AC19: el equipo de papers ───────────────────────────────────────────────

@pytest.mark.parametrize("respuestas", [BAJO, MEDIO, ALTO])
def test_el_equipo_de_papers_es_valido_con_su_bucle_y_su_compuerta(respuestas):
    resultado = validate_design(_papers(), respuestas)
    assert resultado.valid and not resultado.issues, resultado.issues
    assert tuple(a.id for a in resultado.design.agents) == EQUIPO
    parametros = {c.id: c.params for c in resultado.design.controls}
    assert parametros["review_loop"] == {"threshold": 80, "max_loops": 3}
    assert parametros["source_abstention"] == {"min_sources": 3}
    assert "scientific_gate" in resultado.required_controls
    bucle = loader.load(get_catalog().teams["paper_cientifico"].template).graph.loops[0]
    assert bucle.on_exhausted == "stop"


def test_se_pueden_editar_sus_instrucciones():
    diseno = _papers()
    diseno["agents"][1]["instructions"] = "Escribe en inglés."
    assert validate_design(diseno, ALTO).design.agents[1].instructions == "Escribe en inglés."


@pytest.mark.parametrize("quitado", ["publicador", "investigador", "redactor", "revisor"])
def test_no_se_puede_quitar_el_publicador_ni_quien_sostiene_un_control(quitado):
    diseno = _papers([a for a in EQUIPO if a != quitado])
    assert ("missing_required_agent", quitado) in _codigos(diseno)


def test_el_formateador_si_se_puede_quitar():
    assert validate_design(_papers([a for a in EQUIPO if a != "formateador"]), ALTO).valid


@pytest.mark.parametrize("cambio,codigo,sujeto", [
    (lambda d: d["agents"][1].update(id="recuperador", name="recuperador"), "unknown_agent", "recuperador"),
    (lambda d: d["agents"][1].update(name="escritor"), "team_agent_renamed", "redactor"),
    (lambda d: d["agents"].append(_agente("publicador")), "duplicate_agent_name", "publicador"),
    (lambda d: d["agents"].reverse(), "wrong_order", "paper_cientifico"),
    (lambda d: d["controls"].remove({"id": "scientific_gate"}), "missing_control", "scientific_gate"),
    (lambda d: _control(d, "review_loop").update(params={"threshold": 60}),
     "team_param_fixed", "review_loop.threshold"),
    (lambda d: _control(d, "review_loop").update(params={"max_loops": 1}),
     "team_param_fixed", "review_loop.max_loops"),
    (lambda d: _control(d, "source_abstention").update(params={"min_sources": 1}),
     "team_param_fixed", "source_abstention.min_sources"),
])
def test_el_equipo_no_se_altera(cambio, codigo, sujeto):
    diseno = _papers()
    cambio(diseno)
    # Con riesgo bajo: lo exige el equipo, no el riesgo.
    assert (codigo, sujeto) in _codigos(diseno, BAJO)
