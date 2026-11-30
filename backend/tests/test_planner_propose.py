"""SPEC-043 / T31.2 — propuesta del plan por el LLM (AC1, AC3, AC12). LLM simulado."""
import asyncio
import json
import os

os.environ.setdefault("DEBUG", "true")
os.environ.setdefault("SECRET_KEY", "ci-secret-not-for-prod")

import pytest  # noqa: E402

from app.platform.planner import build_catalog, propose as propose_mod  # noqa: E402
from app.platform.planner.propose import (  # noqa: E402
    DEFAULT_TEMPERATURE, INVALID_JSON, INVALID_SCHEMA, LLM_UNAVAILABLE,
    PlanProposalError, propose_plan,
)
from app.platform.planner.validate import MUST_END_WITH_CLOSING_AGENT, UNKNOWN_AGENT  # noqa: E402
from app.platform.projects import loader  # noqa: E402

COMPLETO = ["investigador", "redactor", "revisor", "formateador", "publicador"]
ARTICULO = {"title": "Aerogeles", "focus": "Aislamiento térmico", "keywords": ["aerogel", "sílice"]}


@pytest.fixture(scope="module")
def catalogo():
    return build_catalog(loader.load("alejandria-magazine"))


def plan_json(nombres, **extra):
    return json.dumps({"agents": [{"name": n, "reason": f"porque {n}"} for n in nombres],
                       "rationale": "resumen", **extra})


class FakeLLM:
    """Respuestas en orden; una excepción en la lista se lanza. Registra las llamadas."""
    def __init__(self, *respuestas):
        self.respuestas = list(respuestas)
        self.llamadas = []

    async def __call__(self, prompt, **kw):
        self.llamadas.append({"prompt": prompt, **kw})
        r = self.respuestas.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def correr(catalogo, fake, monkeypatch, **kw):
    monkeypatch.setattr(propose_mod, "call_llm", fake)
    return asyncio.run(propose_plan(catalogo, kw.pop("article", ARTICULO), **kw))


# ── AC1 ─────────────────────────────────────────────────────────────────────

def test_plan_valido_a_la_primera_con_motivo_por_agente(catalogo, monkeypatch):
    fake = FakeLLM(plan_json(COMPLETO))
    p = correr(catalogo, fake, monkeypatch)
    assert p.sequence == tuple(COMPLETO)
    assert all(s.reason for s in p.steps)
    assert p.attempts == 1 and len(fake.llamadas) == 1
    assert p.as_dict()["valid"] is True


def test_acepta_json_envuelto_en_texto_o_bloque(catalogo, monkeypatch):
    p = correr(catalogo, FakeLLM("Claro:\n```json\n" + plan_json(COMPLETO) + "\n```"), monkeypatch)
    assert p.sequence == tuple(COMPLETO)


def test_el_prompt_lista_solo_el_catalogo_y_el_articulo(catalogo, monkeypatch):
    fake = FakeLLM(plan_json(COMPLETO))
    correr(catalogo, fake, monkeypatch, context_hint="audiencia general")
    prompt = fake.llamadas[0]["prompt"]
    for n in catalogo.names():
        assert n in prompt
    assert "Aerogeles" in prompt and "aerogel" in prompt and "audiencia general" in prompt


def test_cuerpo_existente_permite_omitir_investigador_y_redactor(catalogo, monkeypatch):
    art = {**ARTICULO, "existing_output": True}
    p = correr(catalogo, FakeLLM(plan_json(["revisor", "formateador", "publicador"])),
               monkeypatch, article=art)
    assert p.sequence == ("revisor", "formateador", "publicador")


# ── Modelo y temperatura ────────────────────────────────────────────────────

def test_temperatura_baja_por_defecto_y_modelo_de_la_cascada(catalogo, monkeypatch):
    monkeypatch.setattr(propose_mod, "resolve_agent_temperature", lambda *a, **k: None)
    monkeypatch.setattr(propose_mod, "resolve_agent_model", lambda *a, **k: "m-test")
    fake = FakeLLM(plan_json(COMPLETO))
    p = correr(catalogo, fake, monkeypatch)
    assert fake.llamadas[0]["temperature"] == DEFAULT_TEMPERATURE <= 0.3
    assert fake.llamadas[0]["model"] == "m-test" and p.model == "m-test"


def test_los_ajustes_del_agente_mandan_en_la_cascada(catalogo, monkeypatch):
    fake = FakeLLM(plan_json(COMPLETO))
    correr(catalogo, fake, monkeypatch, agent_settings={"planner": {"temperature": 0.4}})
    assert fake.llamadas[0]["temperature"] == 0.4


def test_la_temperatura_se_recorta_en_el_dispatcher(monkeypatch):
    # El recorte vive en call_llm (_clamp_temperature); el planificador lo hereda.
    from app.platform.llm import _clamp_temperature
    assert _clamp_temperature(1.5, "anthropic") == 1.0


# ── AC3: un único reintento con el motivo ───────────────────────────────────

def test_plan_invalido_se_reintenta_una_vez_con_el_motivo(catalogo, monkeypatch):
    fake = FakeLLM(plan_json(["redactor", "inventado", "publicador"]), plan_json(COMPLETO))
    p = correr(catalogo, fake, monkeypatch)
    assert p.attempts == 2 and len(fake.llamadas) == 2
    assert UNKNOWN_AGENT in fake.llamadas[1]["prompt"] and "inventado" in fake.llamadas[1]["prompt"]
    assert "RECHAZADA" not in fake.llamadas[0]["prompt"]


def test_segundo_plan_invalido_termina_en_error_por_regla_sin_plan_por_defecto(catalogo, monkeypatch):
    fake = FakeLLM(plan_json(["redactor"]), plan_json(["redactor", "revisor"]))
    with pytest.raises(PlanProposalError) as ei:
        correr(catalogo, fake, monkeypatch)
    e = ei.value
    assert len(fake.llamadas) == 2  # nunca un tercer intento
    assert e.attempts == 2
    assert MUST_END_WITH_CLOSING_AGENT in {i.code for i in e.issues}
    assert MUST_END_WITH_CLOSING_AGENT in e.reason
    assert "agents" not in e.as_dict() and e.as_dict()["valid"] is False


def test_reintento_tras_json_roto(catalogo, monkeypatch):
    fake = FakeLLM("no es json", plan_json(COMPLETO))
    p = correr(catalogo, fake, monkeypatch)
    assert p.attempts == 2 and INVALID_JSON in fake.llamadas[1]["prompt"]


def test_esquema_incorrecto_se_reintenta_y_luego_falla(catalogo, monkeypatch):
    sin_motivo = json.dumps({"agents": [{"name": "redactor"}]})
    with pytest.raises(PlanProposalError) as ei:
        correr(catalogo, FakeLLM(sin_motivo, '{"plan": []}'), monkeypatch)
    assert {i.code for i in ei.value.issues} == {INVALID_SCHEMA}


# ── AC12: falla cerrado ─────────────────────────────────────────────────────

def test_llm_que_no_responde_falla_cerrado_sin_reintentar(catalogo, monkeypatch):
    fake = FakeLLM(TimeoutError("sin respuesta"))
    with pytest.raises(PlanProposalError) as ei:
        correr(catalogo, fake, monkeypatch)
    assert len(fake.llamadas) == 1
    assert LLM_UNAVAILABLE in {i.code for i in ei.value.issues}
    assert "sin respuesta" in ei.value.reason


@pytest.mark.parametrize("raw", ["", "   ", "texto sin llaves", "{roto", "[1, 2]"])
def test_json_no_valido_dos_veces_falla_cerrado(catalogo, monkeypatch, raw):
    with pytest.raises(PlanProposalError):
        correr(catalogo, FakeLLM(raw, raw), monkeypatch)


def test_nunca_se_cae_a_la_secuencia_de_la_plantilla(catalogo, monkeypatch):
    # Incluso con un LLM que devuelve basura, jamás se devuelve template_sequence.
    with pytest.raises(PlanProposalError):
        correr(catalogo, FakeLLM("x", "y"), monkeypatch)
