"""#784: los agentes genéricos (`.agent.md`) componen un pipeline de verdad.

La salida de uno llega al siguiente, un revisor puede rechazar y un fallo del LLM detiene la
ejecución en vez de pasar como resultado. Se compila el grafo con el orquestador; solo se
simulan el LLM y la envoltura de nodo (que escribe en la base de datos).
"""
import asyncio
import os
import uuid

os.environ.setdefault("DEBUG", "true")
os.environ.setdefault("SECRET_KEY", "ci-secret-not-for-prod")

import pytest  # noqa: E402

from app.modules.agents.adapters import generic  # noqa: E402
from app.modules.agents.application import use_cases  # noqa: E402


@pytest.fixture
def perfiles(tmp_path, monkeypatch):
    """Crea perfiles `.agent.md` temporales; el prompt de cada uno empieza por su nombre."""
    rutas = {}

    def crear(nombre, role="", prompt_template=None):
        ruta = tmp_path / f"{nombre}.agent.md"
        plantilla = prompt_template or f"AGENTE {nombre}"
        ruta.write_text(
            f"---\nrole: '{role}'\nprompt_template: '{plantilla}'\n---\n# {nombre}\n", encoding="utf-8",
        )
        rutas[nombre] = ruta
        return nombre

    monkeypatch.setattr(generic, "find_profile", rutas.get)
    return crear


@pytest.fixture
def llm(monkeypatch):
    """LLM simulado: `llm.respuestas[agente]` es una cadena, una lista o una excepción."""

    class Falso:
        def __init__(self):
            self.respuestas = {}
            self.llamadas = []

        def prompts(self, agente):
            return [p for a, p in self.llamadas if a == agente]

        async def __call__(self, prompt, **_):
            agente = prompt.split()[1]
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


def _ejecutar(flujo, monkeypatch):
    def envoltura(_nombre, runner):
        async def nodo(state):
            return await runner(state)
        return nodo

    monkeypatch.setattr(use_cases, "make_node_wrapper", envoltura)
    grafo = use_cases.Orchestrator.compile_graph(flujo)
    estado = {
        "title": "Un título", "keywords": [], "agent_settings": {}, "agent_output": "",
        "draft_text": "", "feedback": [], "approval_score": 100.0, "loop_count": 0,
        "flow_sequence": flujo,
    }
    return asyncio.run(grafo.ainvoke(estado, {"configurable": {"thread_id": str(uuid.uuid4())}}))


def _nota(score, *comentarios):
    lista = ", ".join(f'"{c}"' for c in comentarios)
    return f'{{"approval_score": {score}, "feedback": [{lista}]}}'


def test_cada_agente_recibe_la_salida_del_anterior(perfiles, llm, monkeypatch):
    flujo = [perfiles("uno"), perfiles("dos"), perfiles("tres")]
    final = _ejecutar(flujo, monkeypatch)
    assert "salida de uno" in llm.prompts("dos")[0]
    assert "salida de dos" in llm.prompts("tres")[0]
    assert final["agent_output"] == "salida de tres"


def test_la_plantilla_puede_colocar_la_salida_anterior_con_su_variable(perfiles, llm, monkeypatch):
    flujo = [perfiles("uno"), perfiles("dos", prompt_template="AGENTE dos resume: {agent_output}")]
    _ejecutar(flujo, monkeypatch)
    prompt = llm.prompts("dos")[0]
    assert "resume: salida de uno" in prompt
    assert prompt.count("salida de uno") == 1


def test_el_revisor_rechaza_y_el_redactor_corrige_con_sus_comentarios(perfiles, llm, monkeypatch):
    flujo = [perfiles("autor"), perfiles("juez", role="reviewer"), perfiles("cierre")]
    llm.respuestas = {"autor": ["v1", "v2"], "juez": [_nota(40, "faltan datos"), _nota(90, "bien")]}
    final = _ejecutar(flujo, monkeypatch)
    assert "v1" in llm.prompts("juez")[0]
    segundo = llm.prompts("autor")[1]
    assert "faltan datos" in segundo and "v1" in segundo
    assert "v2" in llm.prompts("juez")[1]
    # El revisor no pisa el trabajo: lo que sigue recibe la versión aprobada.
    assert "v2" in llm.prompts("cierre")[0]
    # Aprobado, ya no hay comentarios que atender.
    assert "faltan datos" not in llm.prompts("cierre")[0]
    assert final["approval_score"] == 90


def test_agotadas_las_vueltas_el_flujo_se_detiene(perfiles, llm, monkeypatch):
    flujo = [perfiles("autor"), perfiles("juez", role="reviewer"), perfiles("cierre")]
    llm.respuestas = {"juez": _nota(10, "mal")}
    final = _ejecutar(flujo, monkeypatch)
    assert len(llm.prompts("juez")) == generic.review_settings({})[1] == 3
    assert llm.prompts("cierre") == []
    assert final["approval_score"] == 10
    bucle = use_cases._loops_for_flow(flujo, None)[-1]
    assert use_cases.review_exhausted(bucle, final)


def test_un_revisor_sin_nadie_delante_no_deja_pasar_un_suspenso(perfiles, llm, monkeypatch):
    flujo = [perfiles("juez", role="reviewer"), perfiles("cierre")]
    llm.respuestas = {"juez": _nota(10)}
    with pytest.raises(RuntimeError, match="no tiene ningún trabajo"):
        _ejecutar(flujo, monkeypatch)
    assert llm.prompts("cierre") == []


@pytest.mark.parametrize("respuesta", [
    "me parece muy bien", '{"feedback": []}', '{"approval_score": 140}',
    '{"approval_score": "alta"}', '{"approval_score": true}', "{rota",
])
def test_una_revision_ilegible_detiene_la_ejecucion(perfiles, llm, monkeypatch, respuesta):
    flujo = [perfiles("autor"), perfiles("juez", role="reviewer"), perfiles("cierre")]
    llm.respuestas = {"juez": respuesta}
    with pytest.raises(RuntimeError, match="puntuación válida"):
        _ejecutar(flujo, monkeypatch)
    assert llm.prompts("cierre") == []


@pytest.mark.parametrize("respuesta,error", [
    (ConnectionError("Ollama caído"), ConnectionError),
    ("   ", RuntimeError),
])
def test_un_fallo_del_llm_detiene_la_ejecucion(perfiles, llm, monkeypatch, respuesta, error):
    flujo = [perfiles("uno"), perfiles("dos")]
    llm.respuestas = {"uno": respuesta}
    with pytest.raises(error):
        _ejecutar(flujo, monkeypatch)
    assert llm.prompts("dos") == []


def test_sin_revisor_generico_los_bucles_son_los_de_la_plantilla(perfiles):
    flujo = [perfiles("uno"), perfiles("dos")]
    assert use_cases._loops_for_flow(flujo, None) == use_cases.pipeline_templates.loops(None)
