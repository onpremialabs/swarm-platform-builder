"""SPEC-043 / T31.1 — catálogo cerrado y validación del plan (AC2, AC4)."""
import os
from pathlib import Path

os.environ.setdefault("DEBUG", "true")
os.environ.setdefault("SECRET_KEY", "ci-secret-not-for-prod")

import pytest  # noqa: E402

from app.platform.flow_validation import CYCLE, MISSING_DEPENDENCY, WRONG_ORDER  # noqa: E402
from app.platform.planner import build_catalog, validate_plan  # noqa: E402
from app.platform.planner.validate import (  # noqa: E402
    EMPTY_PLAN, MISSING_WRITER, MUST_END_WITH_CLOSING_AGENT, UNKNOWN_AGENT,
)
from app.platform.projects import loader  # noqa: E402

PLANNER_DIR = Path(__file__).resolve().parents[1] / "app" / "platform" / "planner"
COMPLETO = ["investigador", "redactor", "revisor", "formateador", "publicador"]


@pytest.fixture(scope="module")
def catalogo():
    return build_catalog(loader.load("alejandria-magazine"))


def codigos(v):
    return {i.code for i in v.blocking}


# ── Catálogo ────────────────────────────────────────────────────────────────

def test_catalogo_es_el_de_la_plantilla(catalogo):
    assert catalogo.names() == tuple(COMPLETO)
    assert catalogo.closing_agent == "publicador"
    assert catalogo.writer_agents == ("redactor",)
    assert catalogo.get("redactor").capabilities == ("rag_results", "llm", "llm_stream")


def test_perfiles_de_bd_aportan_model_profile_pero_no_agentes(catalogo):
    pkg = loader.load("alejandria-magazine")
    cat = build_catalog(pkg, {"redactor": {"model_profile": "long-context"}, "intruso": {"model_profile": "x"}})
    assert cat.get("redactor").model_profile == "long-context"
    assert cat.get("revisor").model_profile is None
    assert not cat.has("intruso")


# ── AC2 ─────────────────────────────────────────────────────────────────────

def test_plan_completo_es_valido(catalogo):
    assert validate_plan(COMPLETO, catalogo).valid


def test_agente_desconocido_bloquea(catalogo):
    v = validate_plan(["investigador", "redactor", "brujo", "publicador"], catalogo)
    assert not v.valid
    assert UNKNOWN_AGENT in codigos(v)
    assert any(i.agents == ("brujo",) for i in v.blocking)


def test_ciclo_bloquea(catalogo):
    v = validate_plan(["redactor", "revisor", "redactor", "publicador"], catalogo)
    assert CYCLE in codigos(v)


def test_error_de_flow_rules_bloquea_con_motivo_por_regla(catalogo):
    v = validate_plan(["publicador", "redactor"], catalogo)
    assert not v.valid
    assert WRONG_ORDER in codigos(v) or MISSING_DEPENDENCY in codigos(v)
    assert all(i.message for i in v.issues)


def test_publicar_sin_revisor_es_aviso_no_bloqueo(catalogo):
    v = validate_plan(["redactor", "publicador"], catalogo)
    assert v.valid
    assert any(i.severity == "warning" for i in v.issues)


def test_plan_vacio_bloquea(catalogo):
    assert EMPTY_PLAN in codigos(validate_plan([], catalogo))


# ── AC4 ─────────────────────────────────────────────────────────────────────

def test_con_cuerpo_puede_omitir_investigador_y_redactor(catalogo):
    v = validate_plan(["revisor", "formateador", "publicador"], catalogo, existing_output=True)
    assert v.valid, v.issues
    assert validate_plan(["publicador"], catalogo, existing_output=True).valid


def test_sin_cuerpo_siempre_incluye_redactor(catalogo):
    v = validate_plan(["investigador", "publicador"], catalogo, existing_output=False)
    assert MISSING_WRITER in codigos(v)
    assert not validate_plan(["revisor", "formateador", "publicador"], catalogo).valid


def test_siempre_termina_en_el_publicador(catalogo):
    for cuerpo in (True, False):
        v = validate_plan(["investigador", "redactor", "revisor"], catalogo, existing_output=cuerpo)
        assert MUST_END_WITH_CLOSING_AGENT in codigos(v)


def test_el_plan_nunca_se_normaliza_en_silencio(catalogo):
    v = validate_plan(["redactor", "publicador"], catalogo)
    assert v.sequence == ("redactor", "publicador")


# ── Estructural ─────────────────────────────────────────────────────────────

def test_el_modulo_no_importa_agentes_concretos():
    import ast

    for fichero in PLANNER_DIR.glob("*.py"):
        for nodo in ast.walk(ast.parse(fichero.read_text(encoding="utf-8"))):
            if isinstance(nodo, ast.ImportFrom):
                modulos = [nodo.module or ""]
            elif isinstance(nodo, ast.Import):
                modulos = [a.name for a in nodo.names]
            else:
                continue
            for m in modulos:
                assert not m.startswith("app.modules"), f"{fichero.name} importa {m}"
