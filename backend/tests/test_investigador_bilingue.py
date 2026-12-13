"""#834: el Investigador busca en español y en inglés."""
import asyncio
import json

from app.modules.agents.adapters import investigador
from app.platform.capabilities import subqueries as subq

_RESPUESTA = json.dumps([
    {"section": "problem", "question": "¿Qué problema abordan?", "translation": "What problem do they address?"},
    {"section": "method", "question": "¿Qué método usan?"},
])


def test_la_traduccion_acompana_a_su_subpregunta():
    plan = subq.plan("T", _RESPUESTA, 6)
    assert plan[0]["translation"] == "What problem do they address?"
    assert "translation" not in plan[1]
    assert '"translation"' in subq.build_prompt("T", "", 6)


def test_se_busca_en_los_dos_idiomas(monkeypatch):
    consultas = []

    async def llm(*_, **__):
        return _RESPUESTA

    async def buscar(query, **_):
        consultas.append(query)
        return []

    async def backend(*_, **__):
        return "qdrant"

    monkeypatch.setattr("app.platform.llm.call_llm", llm)
    monkeypatch.setattr(investigador, "semantic_search_results", buscar)
    monkeypatch.setattr(investigador, "get_rag_backend", backend)
    asyncio.run(investigador.run_investigador({"title": "Agentes", "article_id": None, "project_id": None}))

    assert "¿Qué problema abordan?" in consultas and "What problem do they address?" in consultas
