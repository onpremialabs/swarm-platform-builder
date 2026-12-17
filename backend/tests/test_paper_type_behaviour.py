"""Secciones y compuerta según el tipo de paper (SPEC-046 / T34.3: AC4, AC5, AC6, AC10, AC20)."""
import pytest

from test_planner_launch import lanzados  # noqa: F401
from test_project_isolation import (  # noqa: F401  (fixtures y ayudas de ese módulo)
    _cabeceras, _token, client, db,
)
from test_paper_type_run import _entorno, _leer, _run
from app.core.database import AsyncSessionLocal
from app.models import ArticleModel, ArticleStatus
from app.modules.agents.adapters import formateador, publicador, redactor, revisor
from app.modules.agents.application import use_cases as orquestador
from app.modules.agents.domain import pipeline_templates
from app.platform import draft_integrity, paper_type_rules
from app.platform import llm as llm_mod
from app.platform.capabilities import binding
from app.platform.publication_gate.export_mode import decide_export_mode
from app.platform.publication_gate.decision import GateState
from app.platform.publication_gate.gate import evaluate_gate
from app.platform.publication_gate.service import evaluate_and_store

SLUG = "paper-cientifico"

ESPERADAS = {
    "design_proposal": [
        "Resumen", "Problema", "Trabajo relacionado y brecha", "Diseño propuesto",
        "Plan de validación", "Riesgos y limitaciones", "Referencias",
    ],
    "system_description": [
        "Resumen", "Motivación", "Trabajo relacionado", "Arquitectura",
        "Estado de implementación", "Limitaciones", "Disponibilidad", "Referencias",
    ],
}
TIPOS = tuple(ESPERADAS)


def _tipo(tipo_id):
    return pipeline_templates.package(SLUG).paper_types.get(tipo_id)


def _manuscrito(tipo_id, secciones=None, declarar=True):
    tipo = _tipo(tipo_id)
    cuerpo = "# Titulo\n\n" + "".join(
        f"## {s}\n\nTexto de la sección.\n\n" for s in (secciones or ESPERADAS[tipo_id]))
    return paper_type_rules.declare_type(cuerpo, tipo) if declarar else cuerpo


async def _evaluar(tipo_id, texto):
    compuerta = pipeline_templates.package(SLUG).gate
    informe = await evaluate_gate(texto, [], compuerta, paper_type=_tipo(tipo_id))
    criterio = next(c for c in informe.criteria if c.criterion == "imrad_structure")
    return criterio, informe


def _problemas(criterio):
    return {(e["section"], e["problem"]) for e in criterio.evidence}


# ── AC4, AC5: lo que se le pide al Redactor ─────────────────────────────────

async def _prompt_del_redactor(tipo_id, borrador=None, **extra):
    """Ejecuta el Redactor con un LLM de mentira y devuelve `(prompts, resultado)`."""
    prompts = []

    async def stream(prompt, **kw):
        prompts.append(prompt)
        llm_mod._anotar_motivo_parada("stop")
        yield borrador or _manuscrito(tipo_id or "design_proposal", declarar=False)

    estado = {
        "title": "T", "keywords": [], "research_data": "", "sources": [],
        "agent_settings": {}, "article_id": None, "_log": lambda *a, **k: None,
        "project_slug": SLUG, "paper_type": tipo_id,
        binding.CLAVE_ESTADO: binding.CapabilityBundle({"llm_stream": stream}),
    }
    estado.update(extra)
    return prompts, await redactor.run_redactor(estado)


def _encabezados_pedidos(prompt):
    bloque = prompt[prompt.index("### TIPO DE PAPER"):]
    return [l[3:].split(" — ")[0] for l in bloque.splitlines() if l.startswith("## ")]


@pytest.mark.asyncio
@pytest.mark.parametrize("tipo_id", TIPOS)
async def test_ac4_ac5_el_borrador_se_pide_con_las_secciones_del_tipo_en_orden(tipo_id):
    (prompt,), _ = await _prompt_del_redactor(tipo_id, context_description="Lo que propongo")
    pedidos = [h for h in _encabezados_pedidos(prompt)]
    opcional = {"design_proposal": "Evidencia preliminar",
                "system_description": "Evaluación ilustrativa"}[tipo_id]
    assert [h for h in pedidos if h != opcional] == ESPERADAS[tipo_id][:-1]   # sin referencias
    assert "No escribas la sección de referencias" in prompt
    assert "PROHIBIDO incluir estas secciones: Resultados, Results" in prompt
    assert "- Resultados\n" not in prompt and "- Metodología\n" not in prompt
    assert _tipo(tipo_id).writer_instructions.strip() in prompt


@pytest.mark.asyncio
@pytest.mark.parametrize("extra", [
    {"feedback": ["Corrige"], "draft_text": "previo"},
    {"agent_settings": {"redactor": {"prompt_template": "Mi plantilla: {title}"}}},
    {"article_outline": "Un apartado sobre seguridad"},
])
async def test_las_secciones_del_tipo_mandan_en_cualquier_forma_de_prompt(extra):
    prompts, _ = await _prompt_del_redactor("design_proposal", context_description="X", **extra)
    assert "### TIPO DE PAPER: Propuesta de diseño" in prompts[0]
    if "article_outline" in extra:
        assert "SUBSECCIONES PEDIDAS POR EL AUTOR" in prompts[0]
        assert "en lugar de los estándar" not in prompts[0]


@pytest.mark.asyncio
async def test_el_prompt_en_ingles_usa_los_titulos_en_ingles():
    borrador = "".join(
        f"## {s.titles['en'][0]}\n\nText.\n\n" for s in _tipo("design_proposal").sections
        if not s.optional)
    (prompt,), _ = await _prompt_del_redactor(
        "design_proposal", borrador,
        agent_settings={"redactor": {"output_language": "en"}}, context_description="X")
    assert "## Proposed design — only from the author material" in prompt
    assert "Do NOT include these sections: Resultados, Results" in prompt


@pytest.mark.asyncio
@pytest.mark.parametrize("tipo_id", [None, "empirical"])
async def test_ac3_sin_tipo_el_redactor_pide_imrad_como_siempre(tipo_id):
    imrad = "".join(f"## {s}\n\nTexto.\n\n" for s in
                    ("Introducción", "Métodos", "Resultados", "Discusión"))
    (prompt,), _ = await _prompt_del_redactor(tipo_id, imrad)
    assert "- Resultados\n- Discusión" in prompt and "TIPO DE PAPER" not in prompt
    assert "MATERIAL DEL AUTOR" not in prompt


def test_las_secciones_obligatorias_contra_el_truncado_son_las_del_tipo():
    compuerta = pipeline_templates.package(SLUG).gate
    ids = [c for c, _ in draft_integrity.required_sections(compuerta, _tipo("design_proposal"))]
    assert ids == ["abstract", "problem", "related_work", "proposed_design",
                   "validation_plan", "risks_limitations"]


@pytest.mark.asyncio
async def test_un_borrador_al_que_le_falta_una_seccion_del_tipo_no_pasa_al_revisor():
    incompleto = "## Resumen\n\nTexto.\n\n## Problema\n\nTexto.\n"
    with pytest.raises(RuntimeError, match="proposed_design"):
        await _prompt_del_redactor("design_proposal", incompleto, context_description="X")


# ── AC20: el origen de cada sección ─────────────────────────────────────────

@pytest.mark.asyncio
async def test_ac20_cada_seccion_lleva_su_origen_y_el_material_del_autor():
    (prompt,), _ = await _prompt_del_redactor(
        "system_description", context_description="Un orquestador de agentes",
        components=[{"name": "Motor\n## Resultados", "status": "implemented"},
                    {"name": "Sandbox", "status": "planned"}])
    reglas = dict(l[3:].split(" — ") for l in prompt.splitlines()
                  if l.startswith("## ") and " — " in l)
    assert reglas["Motivación"].startswith("de las fuentes")
    assert reglas["Trabajo relacionado"].startswith("de las fuentes")
    for seccion in ("Arquitectura", "Estado de implementación", "Limitaciones", "Disponibilidad"):
        assert reglas[seccion].startswith("solo del material del autor")
    assert reglas["Resumen"].startswith("solo resume")
    assert "«no declarada»" in prompt
    material = prompt[prompt.index("<<<"):prompt.index(">>>")]
    assert "Un orquestador de agentes" in material and "- Sandbox: planificado" in material
    assert "- Motor ## Resultados: implementado" in material          # una línea: es un dato


@pytest.mark.asyncio
async def test_ac20_sin_cobertura_solo_se_dice_de_secciones_de_literatura():
    cobertura = {"coverage": [{"section": "related_work", "label": "Trabajo relacionado y brecha",
                               "covered": False}]}
    (prompt,), _ = await _prompt_del_redactor(
        "design_proposal", context_description="X", research_coverage=cobertura)
    aviso = prompt[prompt.index("EVIDENCIA SIN COBERTURA"):]
    assert "Trabajo relacionado y brecha" in aviso and "Mantén el encabezado" in aviso
    assert "Diseño propuesto" not in aviso.split("\n")[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("extra", [{"context_description": ""}, {"context_description": "   "}])
async def test_ac20_sin_descripcion_se_pide_antes_de_lanzar_y_no_corre_nada(db, lanzados, extra):
    autora, proy, art = await _entorno()
    r = await _run(autora, proy, art, paper_type="design_proposal", **extra)
    assert r.status_code == 422, r.text
    assert r.json()["detail"]["code"] == "description_required"
    assert lanzados == [] and (await _leer(art)).paper_type is None


@pytest.mark.asyncio
async def test_el_tipo_por_defecto_no_exige_descripcion(db, lanzados):
    autora, proy, art = await _entorno()
    assert (await _run(autora, proy, art, paper_type="empirical")).status_code == 200


def test_el_revisor_recibe_la_estructura_del_tipo():
    marco = revisor._marco_del_autor(
        {"title": "T", "project_slug": SLUG, "paper_type": "design_proposal"})
    assert "Propuesta de diseño" in marco and "do not ask for them: Resultados" in marco
    assert "Paper type" not in revisor._marco_del_autor({"title": "T", "project_slug": SLUG})


# ── AC6: la cabecera ────────────────────────────────────────────────────────

def test_la_declaracion_va_en_la_cabecera_y_es_idempotente():
    tipo = _tipo("design_proposal")
    texto = "# Titulo\n\n**Tipo de paper:** Estudio empírico\n\n## Resumen\n\nTexto.\n"
    declarado = paper_type_rules.declare_type(texto, tipo)
    assert declarado.startswith("# Titulo\n\n**Tipo de paper:** Propuesta de diseño\n\n## Resumen")
    assert "empírico" not in declarado
    assert paper_type_rules.declare_type(declarado, tipo) == declarado
    assert paper_type_rules.declare_type("## Resumen\n", tipo).startswith("**Tipo de paper:**")


@pytest.mark.asyncio
async def test_el_formateador_declara_el_tipo():
    estado = {"draft_text": "## Resumen\n\nTexto.\n", "sources": [], "agent_settings": {},
              "project_slug": SLUG, "paper_type": "design_proposal"}
    out = await formateador.run_formateador(estado)
    assert out["formatted_text"].startswith("**Tipo de paper:** Propuesta de diseño")


# ── AC6: la compuerta ───────────────────────────────────────────────────────

@pytest.mark.asyncio
@pytest.mark.parametrize("tipo_id", TIPOS)
async def test_un_manuscrito_del_tipo_supera_la_estructura_y_el_informe_lo_nombra(tipo_id):
    criterio, informe = await _evaluar(tipo_id, _manuscrito(tipo_id))
    assert criterio.status.value == "passed", criterio.evidence
    resumen = informe.explanations["imrad_structure"]["summary"]
    assert resumen["paper_type"] == {"id": tipo_id, "name": _tipo(tipo_id).name}
    assert "results" not in resumen["sections"]


@pytest.mark.asyncio
async def test_vale_en_ingles():
    tipo = _tipo("design_proposal")
    texto = paper_type_rules.declare_type(
        "".join(f"## {s.titles['en'][0]}\n\nText.\n\n" for s in tipo.sections if not s.optional),
        tipo, "en")
    criterio, _ = await _evaluar("design_proposal", texto)
    assert criterio.status.value == "passed", criterio.evidence


@pytest.mark.asyncio
async def test_seccion_ausente_bloquea():
    secciones = [s for s in ESPERADAS["design_proposal"] if s != "Plan de validación"]
    criterio, informe = await _evaluar("design_proposal", _manuscrito("design_proposal", secciones))
    assert _problemas(criterio) == {("validation_plan", "missing")}
    assert criterio in informe.blockers


@pytest.mark.asyncio
async def test_seccion_fuera_de_orden_bloquea():
    s = list(ESPERADAS["system_description"])
    s[3], s[4] = s[4], s[3]
    criterio, _ = await _evaluar("system_description", _manuscrito("system_description", s))
    assert ("implementation_status", "out_of_order") in _problemas(criterio)


@pytest.mark.asyncio
@pytest.mark.parametrize("tipo_id", TIPOS)
@pytest.mark.parametrize("encabezado", [
    "## Resultados", "## Results", "### 3. Resultados", "## **Resultados**", "**Results**",
    "## Resultados y discusión",
])
async def test_una_seccion_de_resultados_bloquea(tipo_id, encabezado):
    texto = _manuscrito(tipo_id) + f"\n{encabezado}\n\nHallazgos.\n"
    criterio, informe = await _evaluar(tipo_id, texto)
    assert ("results", "forbidden") in _problemas(criterio)
    assert criterio in informe.blockers


@pytest.mark.asyncio
async def test_la_palabra_resultados_en_la_prosa_no_bloquea():
    texto = _manuscrito("design_proposal") + "\nLos resultados esperados se medirán.\n"
    criterio, _ = await _evaluar("design_proposal", texto)
    assert criterio.status.value == "passed", criterio.evidence


@pytest.mark.asyncio
@pytest.mark.parametrize("titulo,posicion,problema", [
    ("Evidencia preliminar", 3, None),
    ("Evidencia preliminar", 5, "out_of_order"),
    ("Preliminary evidence", 1, "out_of_order"),     # en otro idioma y fuera de sitio
])
async def test_la_seccion_opcional_solo_en_su_sitio(titulo, posicion, problema):
    secciones = list(ESPERADAS["design_proposal"])
    secciones.insert(posicion, titulo)
    criterio, _ = await _evaluar("design_proposal", _manuscrito("design_proposal", secciones))
    if problema is None:
        assert criterio.status.value == "passed", criterio.evidence
    else:
        assert problema in {p for _s, p in _problemas(criterio)}


@pytest.mark.asyncio
async def test_sin_declarar_el_tipo_en_la_cabecera_bloquea():
    criterio, _ = await _evaluar("design_proposal", _manuscrito("design_proposal", declarar=False))
    assert _problemas(criterio) == {("design_proposal", "type_not_declared")}


@pytest.mark.asyncio
async def test_al_reevaluar_se_exigen_las_secciones_del_tipo_y_se_conserva_lo_no_cubierto(db):
    _, _, art = await _entorno(body=_manuscrito("design_proposal"), paper_type="design_proposal")
    compuerta = pipeline_templates.package(SLUG).gate
    sin = [{"section": "related_work", "label": "Trabajo relacionado y brecha"}]
    async with AsyncSessionLocal() as s:
        a = await s.get(ArticleModel, art.id)
        primero, _ = await evaluate_and_store(s, a, compuerta, uncovered_sections=sin)
        await s.commit()
        segundo, _ = await evaluate_and_store(s, a, compuerta)      # reevaluación
        for informe in (primero, segundo):
            assert informe.criteria["paper_type"] == "design_proposal"
            assert informe.criteria["uncovered_sections"] == sin
            criterio = next(c for c in informe.criteria["criteria"]
                            if c["criterion"] == "imrad_structure")
            assert criterio["status"] == "passed", criterio      # presente: cuenta (AC10)
            assert criterio["summary"]["paper_type"]["name"] == "Propuesta de diseño"
            assert criterio["summary"]["uncovered"] == ["Trabajo relacionado y brecha"]


@pytest.mark.asyncio
async def test_un_tipo_que_la_plantilla_ya_no_declara_no_se_aprueba(db):
    _, _, art = await _entorno(body="## Resumen\n", paper_type="tipo_retirado")
    async with AsyncSessionLocal() as s:
        a = await s.get(ArticleModel, art.id)
        informe, _ = await evaluate_and_store(s, a, pipeline_templates.package(SLUG).gate)
    criterio = next(c for c in informe.criteria["criteria"] if c["criterion"] == "imrad_structure")
    assert criterio["status"] == "not_verified" and informe.criteria["passed"] is False


@pytest.mark.asyncio
@pytest.mark.parametrize("enforce", [True, False])
async def test_el_publicador_evalua_con_el_tipo_y_bloquear_impide_exportar_la_final(
    db, monkeypatch, enforce,
):
    from app.core.config import settings

    monkeypatch.setattr(settings, "PUBLICATION_GATE_ENFORCE", enforce)
    _, proy, art = await _entorno(paper_type="design_proposal")
    texto = _manuscrito("design_proposal", declarar=False) + "\n## Resultados\n\nHallazgos.\n"
    cobertura = {"coverage": [{"section": "related_work", "label": "Trabajo relacionado y brecha",
                               "covered": False}]}
    out = await publicador.run_publicador({
        "article_id": art.id, "project_slug": SLUG, "paper_type": "design_proposal",
        "formatted_text": texto, "sources": [], "research_coverage": cobertura,
        "agent_settings": {},
    })
    a = await _leer(art)
    assert "**Tipo de paper:** Propuesta de diseño" in a.body
    assert out["gate_failed"] is enforce
    assert a.status == (ArticleStatus.DRAFT if enforce else ArticleStatus.IN_REVIEW)
    from app.platform.publication_gate.service import latest_report
    async with AsyncSessionLocal() as s:
        informe = await latest_report(s, art.id)
    assert informe.criteria["passed"] is False
    assert [u["section"] for u in informe.criteria["uncovered_sections"]] == ["related_work"]
    # Aunque alguien lo publique con el modo aviso, la versión final no sale.
    modo = decide_export_mode(status=ArticleStatus.PUBLISHED, gate_required=True,
                              gate=GateState(passed=informe.criteria["passed"], current=True))
    assert modo.draft and "gate_blockers" in modo.reasons


@pytest.mark.asyncio
async def test_el_pipeline_avisa_de_las_secciones_sin_evidencia(db, monkeypatch):
    from app.modules.agents.adapters import investigador

    autora, _, art = await _entorno()
    eventos = []
    oferta = [{"section": "problem", "label": "Problema", "queries": ["¿Qué?"]}]

    async def falso(state):
        return {"research_data": "d", "sources": [], "research_coverage": {"search_offer": oferta}}

    monkeypatch.setattr(investigador, "run_investigador", falso)
    monkeypatch.setattr(orquestador, "publish_event", lambda _id, e: eventos.append(e))
    await orquestador.Orchestrator.run(
        article_id=art.id, author_id=autora.id, title="T", keywords=[], scientific_format="apa",
        flow_sequence=["investigador"], paper_type="design_proposal")
    assert [e["sections"] for e in eventos if e["type"] == "coverage_gap"] == [oferta]
