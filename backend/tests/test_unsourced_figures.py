"""Cifras sin origen en propuesta y descripción de sistema (SPEC-046 / T34.9 / AC17)."""
import pytest

from test_paper_type_run import _entorno
from test_project_isolation import db  # noqa: F401  (fixture)
from app.core.database import AsyncSessionLocal
from app.models import ArticleModel
from app.models.citation_link import CitationLinkModel
from app.modules.agents.domain import pipeline_templates
from app.platform import paper_type_rules
from app.platform.figures import canonical, figures, numbers
from app.platform.publication_gate import unsourced_figures as uf
from app.platform.publication_gate.explain import explain
from app.platform.publication_gate.gate import evaluate_gate
from app.platform.publication_gate.service import evaluate_and_store, is_current
from app.platform.publication_gate.unsourced_figures import CRITERION, check_unsourced_figures

SLUG = "paper-cientifico"


def _cuerpo(texto, tipo="design_proposal"):
    """Un manuscrito con la estructura del tipo y `texto` en una sección."""
    pt = pipeline_templates.package(SLUG).paper_types.get(tipo)
    secciones = {
        "design_proposal": ["Resumen", "Problema", "Trabajo relacionado y brecha", "Diseño propuesto",
                            "Plan de validación", "Riesgos y limitaciones", "Referencias"],
        "system_description": ["Resumen", "Motivación", "Trabajo relacionado", "Arquitectura",
                               "Estado de implementación", "Limitaciones", "Disponibilidad", "Referencias"],
    }[tipo]
    cuerpo = "# Titulo\n\n" + "".join(f"## {s}\n\n{texto if s == 'Resumen' else 'Texto.'}\n\n" for s in secciones)
    return paper_type_rules.declare_type(cuerpo, pt)


def _cifras(texto, origenes=()):
    r = check_unsourced_figures(texto, list(origenes))
    return [e["figure"] for e in r.evidence], r


# ── Qué es una cifra ────────────────────────────────────────────────────────


def test_una_cifra_sin_origen_bloquea_y_se_lista_con_su_frase():
    cifras, r = _cifras("Primera frase. El sistema reduce la latencia un 45% en producción. Otra.")
    assert r.status.value == "failed" and r.blocking
    assert cifras == ["45%"]
    assert r.evidence[0]["sentence"] == "El sistema reduce la latencia un 45% en producción."
    assert r.evidence[0]["line"] == 1


def test_una_cifra_con_origen_pasa_y_sin_cifras_pasa():
    assert _cifras("Latencia de 120 ms y 45% menos.", ["Medimos 120 ms y un 45 % menos"])[1].status.value == "passed"
    assert _cifras("No hay números aquí, solo 3 modos y 4 fases.")[1].status.value == "passed"


@pytest.mark.parametrize("texto", [
    "La versión 0.4.0 y v2 y la release 1.2.",           # versiones
    "Usa SHA-256, GPT-4o, H2O, x86 y Qwen2.5.",            # nombres con número
    "Esto lo muestra García et al., 2019 y (García, 2019; Smith y Lee, 2020a).",  # años de cita
    "García et al. (2019) lo mostró.",
    "Lo dice [12] y [3, 5] y [2-4].",                      # cita numérica
    "Ver la Tabla 2, la Figura 3.1 y la Sección 4.2.",     # rótulos
    "Hay 3 modos, 4 fases, 0 fallos y 12 agentes.",         # enteros 0-12 sin unidad
    "Hay un 5G y 3D, 2FA y la 4th capa.",                  # nombres/ordinales
    "Ver https://ejemplo.org/a/12345 y doi:10.1000/abc.12345 y arXiv:2301.04567.",
    "Contacto ana12345@ejemplo.org.",
])
def test_lo_que_no_cuenta_como_cifra_no_bloquea(texto):
    assert figures(texto) == [], texto


@pytest.mark.parametrize("texto,esperadas", [
    ("Un 13% de los casos.", ["13%"]),
    ("Son 13 nodos.", ["13"]),
    ("Tarda 5 ms y 3 s.", ["5", "3"]),          # un entero pequeño con unidad sí cuenta
    ("Cuesta $5.", ["5"]),
    ("Sube 3%.", ["3%"]),
    ("Con 1.234 documentos y 1,234 usuarios y 4,5 puntos.", ["1.234", "1,234", "4,5"]),
    ("En 2024 se midió.", ["2024"]),            # un año sin cita sí cuenta
])
def test_lo_que_si_cuenta(texto, esperadas):
    assert [f.text for f in figures(texto)] == esperadas


def test_no_se_examinan_referencias_metadatos_ni_encabezados_numerados():
    texto = (
        "# Titulo\nAutores: Ana Pérez 1, Luis Gómez 2\nFecha: 15 de enero de 2026\n"
        "Afiliación: Universidad 4567\n\n"
        "## 3.2 Diseño\n\n1. Primera 4567 capa\n2) Segunda\n\n## Referencias\n\n"
        "[1] Smith, J. (2020). Un libro. 4567 pp.\n"
    )
    # Solo cuenta el 4567 del cuerpo (el de la afiliación y el de la referencia no se examinan, y
    # «3.2», «1.» y «2)» numeran).
    assert [f.text for f in figures(texto)] == ["4567"]
    assert figures(texto)[0].sentence == "Primera 4567 capa"


# ── Normalización ───────────────────────────────────────────────────────────


@pytest.mark.parametrize("a,b", [
    ("4,5", "4.5"), ("4.50", "4,5"), ("1.234", "1234"), ("1,234", "1234"), ("1.234,5", "1,234.5"),
    ("1.234.567", "1,234,567"), ("045", "45"), ("0,5", "0.50"),
])
def test_dos_cifras_son_la_misma_tras_unificar_decimal_y_miles(a, b):
    assert canonical(a) & canonical(b)


@pytest.mark.parametrize("a,b", [("4,5", "5"), ("4,5", "4"), ("1,5", "15"), ("12", "12,5")])
def test_no_se_admite_redondeo(a, b):
    assert not (canonical(a) & canonical(b))


def test_el_porcentaje_forma_parte_de_la_cifra():
    assert _cifras("Mejora un 45%.", ["Mejora 45 por ciento"])[0] == []
    assert _cifras("Mejora un 45%.", ["Hay 45 casos"])[0] == ["45%"]
    assert _cifras("Hay 45 casos.", ["Mejora un 45%"])[0] == ["45"]
    assert _cifras("Mejora un 45 %.", ["Mejora un 45%"])[0] == []


def test_versiones_y_listas_no_son_numeros():
    assert canonical("0.4.0") is None and canonical("1.2.3") is None
    assert "256" in numbers("SHA-256")  # un origen puede decir «SHA-256»: su número sirve


# ── Orígenes ────────────────────────────────────────────────────────────────


class _Art:
    title = "Un sistema con 7 nodos y 33 etiquetas"
    run_description = "Latencia objetivo de 250 ms"
    proposal_text = "Se prevé un 60% de ahorro"
    components = [{"name": "Indexador 24h", "status": "planned"}]


def test_cada_origen_vale_para_sus_cifras():
    textos = uf.origin_texts(_Art())
    for cifra in ("33", "250", "60%", "24"):
        assert _cifras(f"Dato de {cifra} aquí.", textos)[0] == [], cifra
    assert _cifras("Dato de 61% aquí.", textos)[0] == ["61%"]


def test_el_fragmento_de_la_cita_que_acompana_a_la_frase_vale_de_origen():
    class Link:
        claim = "El modelo alcanza una exactitud del 91,2% en el conjunto de prueba"
        excerpt = "…we obtain an accuracy of 91.2% on the held-out set…"

    class Otra:
        claim = "Otra frase distinta"
        excerpt = "… 77% …"

    texto = "El modelo alcanza una exactitud del 91,2% en el conjunto de prueba [F1]. Además un 77% de algo."
    r = check_unsourced_figures(texto, [], [Link(), Otra()])
    assert [e["figure"] for e in r.evidence] == ["77%"]   # el 77% está en un fragmento que no acompaña


def test_un_proveedor_de_origen_registrado_aporta_textos_sin_tocar_la_compuerta():
    class Con:
        title, run_description, proposal_text, components = "t", None, None, None
        tablas = "| medida | valor |\n| p95 | 480 |"

    guardados = list(uf._PROVIDERS)   # otros módulos (p. ej. las tablas del autor) se registran al importarse
    uf._PROVIDERS.clear()
    try:
        assert _cifras("El p95 fue de 480 ms.", uf.origin_texts(Con()))[0] == ["480"]
        uf.register_origin_provider(lambda a: [getattr(a, "tablas", None)])
        assert _cifras("El p95 fue de 480 ms.", uf.origin_texts(Con()))[0] == []
        uf.register_origin_provider(uf._PROVIDERS[-1])   # idempotente
        assert len(uf._PROVIDERS) == 1
    finally:
        uf._PROVIDERS[:] = guardados


def test_sin_origenes_reunidos_no_se_aprueba_por_ausencia():
    r = check_unsourced_figures("Un 45% menos.", None)
    assert r.status.value == "not_verified" and r.blocking


# ── Compuerta ───────────────────────────────────────────────────────────────


def _tipo(tipo_id):
    return pipeline_templates.package(SLUG).paper_types.get(tipo_id)


def _criterio(informe):
    return next((c for c in informe.criteria if c.criterion == CRITERION), None)


@pytest.mark.asyncio
@pytest.mark.parametrize("tipo", ["design_proposal", "system_description"])
async def test_la_compuerta_evalua_el_criterio_en_los_tipos_que_lo_declaran(tipo):
    compuerta = pipeline_templates.package(SLUG).gate
    texto = _cuerpo("Reduce un 45% la latencia.", tipo)
    sin = await evaluate_gate(texto, [], compuerta, paper_type=_tipo(tipo), figure_origins=["Hay 7 nodos"])
    con = await evaluate_gate(texto, [], compuerta, paper_type=_tipo(tipo), figure_origins=["Un 45% menos"])
    assert _criterio(sin).status.value == "failed" and _criterio(sin) in sin.blockers
    assert _criterio(con).status.value == "passed"
    resumen = sin.explanations[CRITERION]
    assert resumen["summary"] == {"code": CRITERION, "found": 1, "figures": ["45%"]}
    assert {"action": "rerun_agent", "agent": "redactor"} in resumen["actions"]
    assert resumen["actions"][-1] == {"action": "edit_text"}


@pytest.mark.asyncio
async def test_ac3_sin_tipo_la_compuerta_no_cambia():
    compuerta = pipeline_templates.package(SLUG).gate
    texto = "## Introducción\nReduce un 45% la latencia, 1234 casos.\n## Referencias\n"
    base = await evaluate_gate(texto, [], compuerta)
    con_origenes = await evaluate_gate(texto, [], compuerta, figure_origins=[])
    nombres = [c.criterion for c in base.criteria]
    assert CRITERION not in nombres
    assert [c.criterion for c in con_origenes.criteria] == nombres
    assert CRITERION not in base.as_dict()["criteria"][0].values()


def test_solo_declaran_el_criterio_los_tipos_que_lo_piden_y_la_compuerta_no_nombra_tipos():
    tipos = pipeline_templates.package(SLUG).paper_types
    assert {t.id for t in tipos.types if t.unsourced_figures} == {"design_proposal", "system_description"}
    from pathlib import Path
    base = Path(uf.__file__).parent
    for fichero in (base / "unsourced_figures.py", base / "gate.py", Path(uf.__file__).parents[1] / "figures.py"):
        assert "design_proposal" not in fichero.read_text(encoding="utf-8")
        assert "system_description" not in fichero.read_text(encoding="utf-8")


def test_unsourced_figures_en_la_plantilla_es_un_booleano(tmp_path):
    from app.platform.projects.paper_types import PaperTypesConfigError, parse_paper_types
    import copy, yaml
    from app.platform.projects import loader  # noqa: F401
    raw = yaml.safe_load(
        (__import__("pathlib").Path(__file__).parents[1] / "projects" / "paper-cientifico" / "template.yaml")
        .read_text(encoding="utf-8"))["paper_types"]
    malo = copy.deepcopy(raw)
    malo["types"][1]["unsourced_figures"] = "sí"
    with pytest.raises(PaperTypesConfigError, match="unsourced_figures"):
        parse_paper_types(malo, pipeline_templates.package(SLUG).gate)


# ── Servicio: informe guardado y reevaluación ───────────────────────────────


async def _evaluar_guardado(art_id):
    async with AsyncSessionLocal() as s:
        a = await s.get(ArticleModel, art_id)
        fila, informe = await evaluate_and_store(s, a, pipeline_templates.package(SLUG).gate)
        await s.commit()
        return a, fila, informe


@pytest.mark.asyncio
async def test_el_informe_versionado_guarda_el_criterio_y_cambiar_la_propuesta_obliga_a_reevaluar(db):
    cuerpo = _cuerpo("Reduce un 45% la latencia.")
    _, _, art = await _entorno(body=cuerpo, paper_type="design_proposal", proposal_text="Latencia 45% menor")
    async with AsyncSessionLocal() as s:
        a = await s.get(ArticleModel, art.id)
        fila, _ = await evaluate_and_store(s, a, pipeline_templates.package(SLUG).gate)
        criterio = next(c for c in fila.criteria["criteria"] if c["criterion"] == CRITERION)
        assert criterio["status"] == "passed" and criterio["summary"]["found"] == 0
        assert is_current(fila, a)
        # La persona sustituye la propuesta: el informe ya no describe el material del autor.
        a.proposal_text = "Otra cosa distinta"
        assert not is_current(fila, a)
        nueva, _ = await evaluate_and_store(s, a, pipeline_templates.package(SLUG).gate)
        c2 = next(c for c in nueva.criteria["criteria"] if c["criterion"] == CRITERION)
        assert c2["status"] == "failed" and c2["evidence"][0]["figure"] == "45%"
        assert nueva.criteria["passed"] is False and is_current(nueva, a)
        await s.rollback()


@pytest.mark.asyncio
async def test_la_descripcion_la_lista_de_componentes_y_la_cita_valen_de_origen_en_el_servicio(db):
    cuerpo = _cuerpo("Procesa 480 documentos al día y la exactitud del 91,2% de la prueba [F1]. Son 33 etiquetas.",
                     "system_description")
    _, _, art = await _entorno(
        body=cuerpo, paper_type="system_description", run_description="Unos 480 documentos al día",
        components=[{"name": "Etiquetador 33", "status": "implemented"}],
    )
    from app.platform.publication_gate.service import text_sha256
    async with AsyncSessionLocal() as s:
        a = await s.get(ArticleModel, art.id)
        s.add(CitationLinkModel(
            article_id=a.id, text_sha256=text_sha256(a.body), citation_key="d#1", claim_index=0,
            claim="Procesa 480 documentos al día y la exactitud del 91,2% de la prueba",
            excerpt="accuracy of 91.2% on the test set", excerpt_sha256="x" * 64, status="not_verified",
        ))
        await s.flush()
        fila, _ = await evaluate_and_store(s, a, pipeline_templates.package(SLUG).gate)
        criterio = next(c for c in fila.criteria["criteria"] if c["criterion"] == CRITERION)
        assert criterio["status"] == "passed", criterio["evidence"]
        await s.rollback()


@pytest.mark.asyncio
async def test_sin_tipo_el_informe_guardado_no_trae_el_criterio_ni_huella_de_origenes(db):
    _, _, art = await _entorno(body="## Introducción\nUn 45% menos.\n")
    _, fila, _ = await _evaluar_guardado(art.id)
    assert all(c["criterion"] != CRITERION for c in fila.criteria["criteria"])
    assert "figure_origins_sha256" not in fila.criteria


def test_la_interfaz_muestra_el_criterio_en_los_dos_idiomas():
    import json
    from pathlib import Path
    src = Path(__file__).resolve().parents[2] / "frontend" / "src" / "projects" / "publicaciones"
    gate_js = (src / "gate.js").read_text(encoding="utf-8")
    assert f"{CRITERION}: 'gate.criteria.{CRITERION}'" in gate_js
    assert "case 'unsourced_figures'" in gate_js and "e.figure" in gate_js
    for lang in ("es", "en"):
        gate = json.loads((src / "i18n" / f"{lang}.json").read_text(encoding="utf-8"))["gate"]
        assert gate["criteria"][CRITERION]
        for clave in ("figure", "originsUnavailable"):
            assert gate["evidence"][clave]
        for clave in ("figuresFound", "noFiguresFound"):
            assert gate["summary"][clave]
