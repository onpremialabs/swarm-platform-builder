"""#829: el tema de un artículo lo fija quien lo pide, no el prompt del agente."""
import asyncio
from pathlib import Path

from app.modules.agents.adapters import redactor, revisor

ADAPTERS = Path(revisor.__file__).parent


def test_ningun_adaptador_impone_un_dominio():
    for fichero in ADAPTERS.glob("*.py"):
        texto = fichero.read_text(encoding="utf-8")
        for fijo in ("LLMOps", "multi-agent systems", "multi-agente", "LangGraph (v2)"):
            assert fijo not in texto, f"{fichero.name}: {fijo}"


def test_el_revisor_juzga_con_lo_que_escribio_el_autor(monkeypatch):
    prompts = []

    async def llm(prompt, **_):
        prompts.append(prompt)
        return '{"approval_score": 95, "coherent": true, "feedback": []}'

    monkeypatch.setattr(revisor, "call_llm", llm)
    asyncio.run(revisor.run_revisor({
        "draft_text": "Un borrador.", "title": "La fotosíntesis", "keywords": ["clorofila"],
        "context_description": "Enfocado en plantas C4.", "article_outline": "1. Hojas",
    }))

    for esperado in ("La fotosíntesis", "clorofila", "Enfocado en plantas C4.", "1. Hojas"):
        assert esperado in prompts[0]


def test_la_correccion_del_redactor_lleva_el_tema_del_articulo():
    for plantilla in (redactor._CORRECTION_TEMPLATE_ES, redactor._CORRECTION_TEMPLATE_EN):
        texto = plantilla.format(title="La fotosíntesis", keywords="clorofila", draft_text="b",
                                 feedback_section="f", context_section="")
        assert "La fotosíntesis" in texto and "clorofila" in texto
