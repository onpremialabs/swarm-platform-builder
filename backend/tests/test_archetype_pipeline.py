"""T33.2 (#793): los arquetipos del catálogo se pasan el trabajo (SPEC-045/AC3, AC5).

Se compila el grafo con el orquestador; solo se simulan el LLM, la búsqueda en la biblioteca y la
envoltura de nodo (que escribe en la base de datos).
"""
import asyncio
import os
import uuid

os.environ.setdefault("DEBUG", "true")
os.environ.setdefault("SECRET_KEY", "ci-secret-not-for-prod")

import pytest  # noqa: E402

from app.modules.agents.adapters import generic  # noqa: E402
from app.modules.agents.application import use_cases  # noqa: E402

FLUJO = ["buscador_contratos", "autor_contratos", "juez_contratos"]
ARQUETIPOS = dict(zip(FLUJO, ["recuperador", "redactor", "revisor"]))
APROBADO = '{"approval_score": 90, "feedback": []}'


@pytest.fixture
def perfiles(tmp_path, monkeypatch):
    """Los tres perfiles de arquetipo, sin plantilla propia: se usa la del arquetipo."""
    rutas = {}
    for nombre, arquetipo in ARQUETIPOS.items():
        ruta = tmp_path / f"{nombre}.agent.md"
        ruta.write_text(f"---\narchetype: {arquetipo}\n---\n# {nombre}\n", encoding="utf-8")
        rutas[nombre] = ruta
    monkeypatch.setattr(generic, "find_profile", rutas.get)
    return rutas


@pytest.fixture
def biblioteca(monkeypatch):
    consultas = []

    async def buscar(**kwargs):
        consultas.append(kwargs)
        return [{"text": "La cláusula 4 limita la responsabilidad.", "doc_title": "Contrato marco"}]

    monkeypatch.setattr(generic, "semantic_search_results", buscar)
    return consultas


@pytest.fixture
def llm(monkeypatch):
    """LLM simulado: `llm.respuestas[agente]` es una cadena, una lista o una excepción."""

    class Falso:
        def __init__(self):
            self.respuestas = {"juez_contratos": APROBADO}
            self.llamadas = []

        def prompts(self, agente):
            return [p for a, p in self.llamadas if a == agente]

        async def __call__(self, prompt, **_):
            agente = next(n for n in FLUJO if f"called {n}." in prompt)
            self.llamadas.append((agente, prompt))
            respuesta = self.respuestas.get(agente, f"salida de {agente}")
            if isinstance(respuesta, list):
                respuesta = respuesta.pop(0)
            if isinstance(respuesta, Exception):
                raise respuesta
            return respuesta

    falso = Falso()
    monkeypatch.setattr(generic, "call_llm", falso)
    return falso


def _ejecutar(monkeypatch, estados=None):
    def envoltura(_nombre, runner):
        async def nodo(state):
            resultado = await runner(state)
            if estados is not None:
                estados.append(resultado)
            return resultado
        return nodo

    monkeypatch.setattr(use_cases, "make_node_wrapper", envoltura)
    grafo = use_cases.Orchestrator.compile_graph(FLUJO)
    estado = {
        "title": "Revisión de un contrato", "keywords": ["responsabilidad"], "agent_settings": {},
        "agent_output": "", "research_data": "", "draft_text": "", "feedback": [],
        "approval_score": 100.0, "loop_count": 0, "flow_sequence": FLUJO,
    }
    return asyncio.run(grafo.ainvoke(estado, {"configurable": {"thread_id": str(uuid.uuid4())}}))


def test_cada_arquetipo_recibe_lo_del_anterior_y_lo_deja_en_su_clave(
    perfiles, biblioteca, llm, monkeypatch,
):
    llm.respuestas.update(buscador_contratos="MATERIAL reunido", autor_contratos="BORRADOR escrito")
    final = _ejecutar(monkeypatch)

    assert final["research_data"] == "MATERIAL reunido"
    assert final["draft_text"] == "BORRADOR escrito"
    assert final["approval_score"] == 90
    autor = llm.prompts("autor_contratos")[0]
    assert autor.count("MATERIAL reunido") == 1
    assert "BORRADOR escrito" in llm.prompts("juez_contratos")[0]


def test_el_recuperador_busca_en_la_biblioteca_del_proyecto(perfiles, biblioteca, llm, monkeypatch):
    _ejecutar(monkeypatch)

    assert len(biblioteca) == 1
    assert biblioteca[0]["agent_name"] == ["buscador_contratos", "__library__"]
    assert biblioteca[0]["query"] == "Revisión de un contrato responsabilidad"
    prompt = llm.prompts("buscador_contratos")[0]
    assert "La cláusula 4 limita la responsabilidad." in prompt and "[Contrato marco]" in prompt


def test_rechazado_el_redactor_recibe_material_borrador_y_comentarios(
    perfiles, biblioteca, llm, monkeypatch,
):
    llm.respuestas.update(
        buscador_contratos="MATERIAL reunido",
        autor_contratos=["VERSION uno", "VERSION dos"],
        juez_contratos=['{"approval_score": 40, "feedback": ["falta la cláusula 4"]}', APROBADO],
    )
    final = _ejecutar(monkeypatch)

    segundo = llm.prompts("autor_contratos")[1]
    for parte in ("MATERIAL reunido", "VERSION uno", "falta la cláusula 4"):
        assert parte in segundo
    assert final["draft_text"] == "VERSION dos"


def test_el_resultado_del_flujo_es_el_borrador(perfiles, biblioteca, llm, monkeypatch):
    llm.respuestas.update(autor_contratos="BORRADOR escrito")
    assert use_cases._generic_result(_ejecutar(monkeypatch), FLUJO) == "BORRADOR escrito"


@pytest.mark.parametrize("quien", ["buscador_contratos", "autor_contratos", "juez_contratos"])
@pytest.mark.parametrize("fallo,error", [
    (ConnectionError("Ollama caído"), ConnectionError),
    ("  ", RuntimeError),
])
def test_si_el_llm_falla_la_ejecucion_se_detiene_sin_pasar_el_error(
    perfiles, biblioteca, llm, monkeypatch, quien, fallo, error,
):
    llm.respuestas[quien] = fallo
    entregado = []
    with pytest.raises(error):
        _ejecutar(monkeypatch, entregado)

    siguientes = FLUJO[FLUJO.index(quien) + 1:]
    assert all(llm.prompts(s) == [] for s in siguientes)
    # Solo entregaron los anteriores al que falló: nada con el error dentro.
    assert len(entregado) == FLUJO.index(quien)
    assert "Ollama caído" not in str(entregado)


def test_un_arquetipo_que_no_esta_en_el_catalogo_detiene_la_ejecucion(llm):
    perfil = {"archetype": "inventado", "prompt_template": ""}
    with pytest.raises(RuntimeError, match="no está en el catálogo"):
        asyncio.run(generic.run_generic_agent("x", {"agent_settings": {}}, perfil))
