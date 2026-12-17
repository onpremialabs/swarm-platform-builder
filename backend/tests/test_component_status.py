"""SPEC-046 / T34.4 (AC7): tabla de estado determinista; el Redactor y el Revisor reciben la lista."""
import asyncio

import pytest

from app.modules.agents.adapters import redactor, revisor
from app.platform import component_status as cs
from app.platform.capabilities import binding

COMPONENTES = [
    {"name": "Motor", "status": "implemented"},
    {"name": "Sandbox | aislado", "status": "planned"},
]


def test_la_tabla_sale_de_la_lista_y_en_orden():
    t = cs.render_table(COMPONENTES, "es")
    filas = t.splitlines()
    assert filas[0] == "**Tabla: Estado de implementación de los componentes**"
    assert "| Componente | Estado |" in filas
    assert "| Motor | Implementado |" in filas
    assert "| Sandbox \\| aislado | Planificado |" in filas
    assert filas.index("| Motor | Implementado |") < filas.index("| Sandbox \\| aislado | Planificado |")


def test_en_ingles_y_sin_lista_no_hay_tabla():
    assert "| Motor | Implemented |" in cs.render_table(COMPONENTES, "en")
    for vacio in (None, [], [{"name": "  ", "status": "planned"}]):
        assert cs.render_table(vacio) == ""
        assert cs.prompt_block(vacio) == ""
        assert cs.insert_table("## A\n\ntexto", vacio) == "## A\n\ntexto"


def test_un_estado_desconocido_cuenta_como_planificado():
    assert cs.normalize([{"name": "X", "status": "hecho"}, {"name": "Y"}]) == [
        {"name": "X", "status": "planned"}, {"name": "Y", "status": "planned"},
    ]


def test_se_inserta_antes_de_las_referencias_y_no_se_duplica():
    borrador = "## Intro\n\nTexto.\n\n## Referencias\n\n1. A."
    una = cs.insert_table(borrador, COMPONENTES, "es")
    assert una.index("Estado de implementación") < una.index("## Referencias")
    assert una.rstrip().endswith("1. A.")
    assert cs.insert_table(una, COMPONENTES, "es") == una
    assert una.count("| Motor |") == 1


def test_sin_referencias_va_al_final_y_sustituye_la_que_el_modelo_escribio():
    con_tabla_del_modelo = (
        "## Intro\n\nTexto.\n\n**Tabla: Estado de implementación de los componentes**\n\n"
        "| Componente | Estado |\n| --- | --- |\n| Motor | Planificado |\n\n## Cierre\n\nFin."
    )
    out = cs.insert_table(con_tabla_del_modelo, COMPONENTES, "es")
    assert "| Motor | Planificado |" not in out and out.count("| Motor | Implementado |") == 1
    assert "## Cierre\n\nFin." in out


def test_no_llama_al_llm(monkeypatch):
    import app.platform.llm as llm

    def explota(*a, **k):
        raise AssertionError("la tabla no debe tocar el LLM")

    monkeypatch.setattr(llm, "call_llm", explota)
    assert cs.insert_table("## A\n\nx", COMPONENTES)


async def _llm(prompt, **kw):
    PROMPTS.append(prompt)
    __import__("app.platform.llm", fromlist=["x"])._anotar_motivo_parada("stop")
    yield ("## Introducción\n\nTexto.\n\n## Metodología\n\nTexto.\n\n## Resultados\n\nTexto.\n\n"
           "## Discusión\n\nTexto.\n\n## Referencias\n\n1. A.")


PROMPTS: list = []


def _state(**extra):
    async def buscar(**kw):
        return []

    st = {
        "title": "T", "keywords": [], "sources": [], "research_data": "ctx", "agent_settings": {},
        "article_id": None,
        binding.CLAVE_ESTADO: binding.CapabilityBundle({"rag_results": buscar, "llm_stream": _llm}),
    }
    st.update(extra)
    return st


def test_el_redactor_recibe_la_lista_y_el_borrador_lleva_la_tabla():
    PROMPTS.clear()
    out = asyncio.run(redactor.run_redactor(_state(components=COMPONENTES)))
    assert "- Motor: Implementado" in PROMPTS[0] and "- Sandbox | aislado: Planificado" in PROMPTS[0]
    assert "| Motor | Implementado |" in out["draft_text"]
    assert out["draft_text"].index("| Motor |") < out["draft_text"].index("## Referencias")


def test_sin_lista_el_redactor_no_cambia():
    PROMPTS.clear()
    out = asyncio.run(redactor.run_redactor(_state(components=[])))
    assert "Estado de implementación" not in PROMPTS[0] + out["draft_text"]


@pytest.mark.parametrize("componentes,esperado", [(COMPONENTES, True), (None, False)])
def test_el_revisor_recibe_la_lista(componentes, esperado):
    vistos = []

    async def llm(prompt, **k):
        vistos.append(prompt)
        return '{"approval_score": 90, "coherent": true, "feedback": []}'

    original = revisor.call_llm
    revisor.call_llm = llm
    try:
        asyncio.run(revisor.run_revisor(
            {"draft_text": "Un borrador.", "loop_count": 0, "agent_settings": {}, "components": componentes}))
    finally:
        revisor.call_llm = original
    assert ("- Motor: Implemented" in vistos[0]) is esperado
    assert ("Planned component as already built" in vistos[0]) is esperado
