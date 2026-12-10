"""#786: los agentes creados desde la interfaz (solo en BD) se ejecutan."""
import asyncio
import os
import uuid

os.environ.setdefault("DEBUG", "true")
os.environ.setdefault("SECRET_KEY", "ci-secret-not-for-prod")

import pytest  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.models import AgentProfileModel  # noqa: E402
from app.modules.agents.adapters import generic  # noqa: E402
from app.modules.agents.application import use_cases  # noqa: E402

PROYECTO, OTRO = uuid.uuid4(), uuid.uuid4()


def _fila(slug, project_id=PROYECTO, **campos):
    base = {"project_id": project_id, "slug": slug, "name": slug, "content": "", "prompt_template": "",
            "is_builtin": False}
    return AgentProfileModel(**{**base, **campos})


@pytest.fixture
def base_de_datos(monkeypatch):
    """BD en memoria con la tabla de perfiles; devuelve una función para guardar filas."""
    motor = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool)
    sesiones = async_sessionmaker(motor, expire_on_commit=False)

    async def preparar():
        async with motor.begin() as conexion:
            await conexion.run_sync(AgentProfileModel.__table__.create)

    asyncio.run(preparar())
    monkeypatch.setattr(use_cases, "AsyncSessionLocal", sesiones)

    def guardar(*filas):
        async def _guardar():
            async with sesiones() as sesion:
                sesion.add_all(filas)
                await sesion.commit()
        asyncio.run(_guardar())

    yield guardar
    asyncio.run(motor.dispose())


def _cargar(flujo, project_id=PROYECTO):
    return asyncio.run(use_cases._load_project_agents(project_id, flujo))


def _ejecutar(flujo, agentes, monkeypatch, respuestas=None, ajustes=None):
    prompts = []

    async def llm(prompt, **_):
        prompts.append(prompt)
        return (respuestas or {}).get(len(prompts), f"salida {len(prompts)}")

    def envoltura(_nombre, runner):
        async def nodo(state):
            return await runner(state)
        return nodo

    monkeypatch.setattr(generic, "call_llm", llm)
    monkeypatch.setattr(use_cases, "make_node_wrapper", envoltura)
    grafo = use_cases.Orchestrator.compile_graph(flujo, None, agentes)
    estado = {"title": "Un título", "keywords": [], "agent_settings": ajustes or {}, "agent_output": "",
              "draft_text": "", "feedback": [], "approval_score": 100.0, "loop_count": 0,
              "flow_sequence": flujo, "project_id": PROYECTO}
    asyncio.run(grafo.ainvoke(estado, {"configurable": {"thread_id": str(uuid.uuid4())}}))
    return prompts


def test_un_flujo_de_agentes_creados_en_la_interfaz_se_ejecuta(base_de_datos, monkeypatch):
    base_de_datos(
        _fila("mi-resumidor", content="# Rol\nResumes contratos."),
        _fila("mi-titulador", prompt_template="Pon titulo a: {agent_output}"),
    )
    flujo = ["mi-resumidor", "mi-titulador"]
    prompts = _ejecutar(flujo, _cargar(flujo), monkeypatch)
    # Sin prompt_template, la descripción de la persona son las instrucciones.
    assert prompts[0].startswith("# Rol\nResumes contratos.")
    assert "Un título" in prompts[0]
    assert prompts[1] == "Pon titulo a: salida 1"


def test_el_prompt_elegido_para_esa_ejecucion_manda(base_de_datos, monkeypatch):
    base_de_datos(_fila("mi-agente", prompt_template="guardado", content="descripción"))
    prompts = _ejecutar(["mi-agente"], _cargar(["mi-agente"]), monkeypatch,
                        ajustes={"mi-agente": {"prompt_template": "de esta ejecucion"}})
    assert prompts == ["de esta ejecucion"]


def test_una_llave_suelta_en_el_prompt_no_tumba_la_ejecucion(base_de_datos, monkeypatch):
    base_de_datos(_fila("mi-agente", prompt_template='Responde así: {"a": 1} y cierra }'))
    prompts = _ejecutar(["mi-agente"], _cargar(["mi-agente"]), monkeypatch)
    assert prompts == ['Responde así: {"a": 1} y cierra }']


def test_solo_se_cargan_los_perfiles_propios_del_proyecto(base_de_datos):
    base_de_datos(
        _fila("mio"),
        _fila("ajeno", project_id=OTRO),
        _fila("mio", project_id=OTRO, content="el de otro"),
        _fila("de-serie", is_builtin=True),
    )
    cargados = _cargar(["mio", "ajeno", "de-serie"])
    assert list(cargados) == ["mio"]
    assert cargados["mio"]["instructions"] == ""
    assert _cargar(["mio"], project_id=None) == {}


def test_un_agente_que_no_existe_sigue_fallando_con_su_nombre(base_de_datos, monkeypatch):
    with pytest.raises(Exception, match="no-existe"):
        _ejecutar(["no-existe"], _cargar(["no-existe"]), monkeypatch)
