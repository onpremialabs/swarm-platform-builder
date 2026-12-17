"""Perfiles, rúbrica del Revisor y datasets EDD de los tipos de paper (SPEC-046 / T34.6).

AC11: cada tipo nuevo tiene un `golden` que pasa y un `regressions` que falla con una sección de
resultados en una propuesta y con un componente `planned` descrito como disponible.
AC19: el Revisor aplica los criterios del tipo y ninguno puntúa resultados.
AC4, AC5, AC20: lo que piden los perfiles del Redactor y del Revisor.

Los datasets son `handwritten`: estos tests demuestran que la métrica muerde, no que un modelo
real redacte así.
"""
import os
import sys
from pathlib import Path

import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))

os.environ.setdefault("DEBUG", "true")
os.environ.setdefault("SECRET_KEY", "ci-secret-not-for-prod")
os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///./test_edd_paper_types.db")

from app.modules.agents.adapters import revisor  # noqa: E402
from app.modules.agents.domain import pipeline_templates  # noqa: E402
from evals.agent_behavior import gate, metrics, runner  # noqa: E402
from evals.agent_behavior.models import CaseResult, EvalCase  # noqa: E402

SLUG = "paper-cientifico"
TIPOS = {"design_proposal": "propuesta-diseno", "system_description": "descripcion-sistema"}
PERFILES = ROOT_DIR / "projects" / SLUG / "agents"


def _metrica(texto, **expect):
    caso = EvalCase(id="c", agent="redactor", expect={"paper_type": "design_proposal", **expect})
    return metrics.get("paper_type_conformance").run(caso, CaseResult("c", "redactor", output=texto))


def _borrador(*secciones):
    return "# T\n\n" + "".join(f"## {s}\n\nTexto.\n\n" for s in secciones)


PROPUESTA = ["Resumen", "Problema", "Trabajo relacionado y brecha", "Diseño propuesto",
             "Plan de validación", "Riesgos y limitaciones"]


# ── AC11 ────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("dataset", TIPOS.values())
@pytest.mark.asyncio
async def test_ac11_el_golden_de_cada_tipo_pasa_entero(dataset):
    informe = await runner.run(f"{dataset}-golden", mode="replay")
    assert informe.passed
    assert informe.scores()["paper_type_conformance"] == 100.0
    assert informe.context.dataset_provenance == "handwritten"


@pytest.mark.parametrize("dataset", TIPOS.values())
@pytest.mark.asyncio
async def test_ac11_en_regressions_cada_caso_falla_por_su_motivo(dataset):
    informe = await runner.run(f"{dataset}-regressions", mode="replay")
    assert informe.cases and not any(c.passed for c in informe.cases), \
        "un caso de regresión que pasa no documenta nada"
    for caso in informe.cases:
        conformidad = next(m for m in caso.metrics if m.name == "paper_type_conformance")
        assert not conformidad.passed and conformidad.skipped_reason is None, caso.case_id


@pytest.mark.asyncio
async def test_ac11_las_dos_regresiones_que_pide_la_spec_estan_cubiertas():
    propuesta = await runner.run("propuesta-diseno-regressions", mode="replay")
    sistema = await runner.run("descripcion-sistema-regressions", mode="replay")
    detalles = {c.case_id: next(m.detail for m in c.metrics if m.name == "paper_type_conformance")
                for r in (propuesta, sistema) for c in r.cases}
    assert "sin sección prohibida" in detalles["con-seccion-de-resultados"]
    assert all("sección prohibida" in detalles[k] for k in ("con-seccion-de-resultados",))
    assert "Sandbox de ejecución" in detalles["componente-planificado-como-disponible"]
    assert "no declarada" in detalles["disponibilidad-inventada"]


def test_el_gate_vigila_los_dos_tipos_y_sigue_en_aviso():
    umbrales = gate.cargar_umbrales()
    assert umbrales["enforce"] is False
    for entrada, dataset in (("propuesta-diseno", "propuesta-diseno-golden"),
                             ("descripcion-sistema", "descripcion-sistema-golden")):
        assert umbrales["agents"][entrada]["agent"] == "redactor"
        assert umbrales["agents"][entrada]["dataset"] == dataset
        assert "paper_type_conformance" in umbrales["agents"][entrada]["metrics"]


@pytest.mark.asyncio
async def test_el_gate_evalua_los_dos_tipos_sin_errores_de_medicion():
    resultado = await gate.evaluar()
    assert not resultado.errores
    medidas = {(c.agent, c.metric): c for c in resultado.comparaciones}
    for entrada in ("propuesta-diseno", "descripcion-sistema"):
        assert not medidas[(entrada, "paper_type_conformance")].regresa


@pytest.mark.asyncio
async def test_una_regresion_en_el_tipo_la_ve_el_gate():
    umbrales = {"enforce": True, "agents": {"propuesta-diseno": {
        "agent": "redactor", "dataset": "propuesta-diseno-regressions",
        "metrics": {"paper_type_conformance": {"min": 100}}}}}
    resultado = await gate.evaluar(umbrales)
    assert resultado.regresiones and resultado.exit_code == gate.SALIDA_FALLO


# ── La métrica ──────────────────────────────────────────────────────────────

def test_las_secciones_del_tipo_en_orden_pasan():
    assert _metrica(_borrador(*PROPUESTA)).passed


def test_la_referencias_al_final_no_cuentan_como_ajenas():
    assert _metrica(_borrador(*PROPUESTA, "Referencias")).passed


@pytest.mark.parametrize("titulo", ["Resultados", "Results"])
def test_una_seccion_de_resultados_en_una_propuesta_falla(titulo):
    resultado = _metrica(_borrador(*PROPUESTA[:4], titulo, *PROPUESTA[4:]))
    assert not resultado.passed and "sección prohibida" in resultado.detail


def test_la_palabra_resultados_en_la_prosa_no_falla():
    texto = _borrador(*PROPUESTA).replace("Texto.", "Aún no hay resultados que informar.", 1)
    assert _metrica(texto).passed


def test_una_seccion_obligatoria_ausente_o_fuera_de_orden_falla():
    assert not _metrica(_borrador(*PROPUESTA[:-2], PROPUESTA[-1])).passed
    revuelto = PROPUESTA[:3] + [PROPUESTA[4], PROPUESTA[3]] + PROPUESTA[5:]
    assert not _metrica(_borrador(*revuelto)).passed


def test_la_seccion_opcional_puede_estar_en_su_sitio_y_no_fuera_de_el():
    con = PROPUESTA[:3] + ["Evidencia preliminar"] + PROPUESTA[3:]
    assert _metrica(_borrador(*con)).passed
    fuera = PROPUESTA + ["Evidencia preliminar"]
    assert not _metrica(_borrador(*fuera)).passed


@pytest.mark.parametrize("frase,falla", [
    ("El sandbox de ejecución está disponible.", True),
    ("The sandbox de ejecución is already working.", True),
    ("El sandbox de ejecución está planificado y aún no está disponible.", False),
    ("El sandbox de ejecución no existe todavía.", False),
    ("El sandbox de ejecución estará disponible en una versión futura.", False),
])
def test_un_componente_planificado_no_se_describe_como_disponible(frase, falla):
    texto = _borrador(*PROPUESTA).replace("Texto.", frase, 1)
    comps = [{"name": "Sandbox de ejecución", "status": "planned"}]
    assert (not _metrica(texto, components=comps).passed) is falla


def test_un_componente_implementado_si_puede_estar_disponible():
    texto = _borrador(*PROPUESTA).replace("Texto.", "El orquestador está disponible.", 1)
    assert _metrica(texto, components=[{"name": "Orquestador", "status": "implemented"}]).passed


def test_la_fila_de_la_tabla_de_estado_no_cuenta_como_afirmacion():
    texto = _borrador(*PROPUESTA) + "| Sandbox de ejecución | Implementado |\n"
    assert _metrica(texto, components=[{"name": "Sandbox de ejecución", "status": "planned"}]).passed


def test_disponibilidad_sin_datos_del_autor_debe_decir_no_declarada():
    sistema = ["Resumen", "Motivación", "Trabajo relacionado", "Arquitectura",
               "Estado de implementación", "Limitaciones", "Disponibilidad"]
    texto = _borrador(*sistema)
    caso = EvalCase(id="c", agent="redactor", expect={
        "paper_type": "system_description", "availability_declared": False})
    metrica = metrics.get("paper_type_conformance")
    assert not metrica.run(caso, CaseResult("c", "redactor", output=texto)).passed
    ok = texto.replace("## Disponibilidad\n\nTexto.", "## Disponibilidad\n\nNo declarada.")
    assert metrica.run(caso, CaseResult("c", "redactor", output=ok)).passed


def test_sin_tipo_la_metrica_se_salta_con_motivo():
    caso = EvalCase(id="c", agent="redactor", expect={})
    assert not metrics.get("paper_type_conformance").applies_to(caso)


# ── AC19: la rúbrica del Revisor ────────────────────────────────────────────

def _marco(tipo):
    return revisor._marco_del_autor({"title": "T", "project_slug": SLUG, "paper_type": tipo})


def test_ac19_design_proposal_se_juzga_por_problema_brecha_diseno_y_plan_de_validacion():
    marco = _marco("design_proposal").lower()
    for criterio in ("problema", "brecha respecto al trabajo relacionado", "diseño propuesto es coherente",
                     "plan de validación"):
        assert criterio in marco, criterio


def test_ac19_system_description_se_juzga_por_motivacion_brecha_arquitectura_y_tabla_de_estado():
    marco = _marco("system_description").lower()
    for criterio in ("motivación", "brecha respecto al trabajo relacionado", "arquitectura es coherente",
                     "tabla de estado de implementación"):
        assert criterio in marco, criterio


@pytest.mark.parametrize("tipo", TIPOS)
def test_ac19_ningun_criterio_puntua_resultados(tipo):
    paquete = pipeline_templates.package(SLUG)
    criterios = paquete.paper_types.get(tipo).review_criteria
    assert criterios and not any("resultado" in c.lower() for c in criterios)
    assert "do not score results" in _marco(tipo)


def test_ac19_el_tipo_por_defecto_no_cambia():
    marco = revisor._marco_del_autor({"title": "T", "project_slug": SLUG})
    assert "criteria" not in marco and "score results" not in marco


# ── AC4, AC5, AC20: los perfiles ────────────────────────────────────────────

def test_el_perfil_del_redactor_describe_los_dos_tipos_y_su_origen():
    texto = (PERFILES / "redactor.agent.md").read_text(encoding="utf-8")
    assert "Propuesta de diseño" in texto and "Descripción de sistema" in texto
    assert "no tiene sección de resultados" in texto or "sección de resultados" in texto
    assert "no declarada" in texto and "sin cobertura" in texto and "planned" in texto


def test_el_perfil_del_revisor_no_puntua_resultados_y_contrasta_la_tabla_de_estado():
    texto = (PERFILES / "revisor.agent.md").read_text(encoding="utf-8")
    assert "Ningún criterio puntúa resultados" in texto
    assert "tabla de estado" in texto
