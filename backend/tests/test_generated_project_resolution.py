"""SPEC-045 / T33.4 (#795), AC15: un proyecto generado usa su plantilla y sus perfiles."""
import asyncio
import os
import uuid

os.environ.setdefault("DEBUG", "true")
os.environ.setdefault("SECRET_KEY", "ci-secret-not-for-prod")

import pytest  # noqa: E402
from pydantic import ValidationError  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.core import database  # noqa: E402
from app.core.config import settings  # noqa: E402
from app.models import (  # noqa: E402
    ProjectCreateDTO, ProjectModel, ProjectTemplateModel, ProjectUseCaseType,
)
from app.modules.agents.adapters import generic  # noqa: E402
from app.modules.agents.application import use_cases  # noqa: E402
from app.modules.agents.domain import pipeline_templates  # noqa: E402
from app.platform.engine.agents import get_agent  # noqa: E402
from app.platform.project_context import ProjectContext  # noqa: E402
from app.platform.projects import generated, profiles, resolution  # noqa: E402

GENERICO = "app.modules.agents.adapters.generic:run_generic_agent"
REDACTOR_DE_SERIE = "app.modules.agents.adapters.redactor:run_redactor"


def _plantilla(*agentes, entrypoint=GENERICO):
    return {
        "version": 1,
        "name": "Informe",
        "agents": [{"name": a, "entrypoint": entrypoint, "requires": ["llm"]} for a in agentes],
        "graph": {"sequence": list(agentes)},
    }


def _perfil(instrucciones, modelo, arquetipo="redactor"):
    return f"---\narchetype: {arquetipo}\nmodels:\n  ollama: {modelo}\n---\n{instrucciones}\n"


@pytest.fixture
def sesiones(monkeypatch):
    motor = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool)
    fabrica = async_sessionmaker(motor, expire_on_commit=False)

    async def preparar():
        async with motor.begin() as conexion:
            await conexion.run_sync(database.Base.metadata.create_all)

    asyncio.run(preparar())
    monkeypatch.setattr(database, "AsyncSessionLocal", fabrica)
    monkeypatch.setattr(use_cases, "AsyncSessionLocal", fabrica)
    monkeypatch.setattr(settings, "LLM_PROVIDER", "ollama")
    yield fabrica
    asyncio.run(motor.dispose())


def _proyecto(sesiones, plantilla=None, perfiles=None):
    """Crea un proyecto generado; sin `plantilla`, queda sin ella."""
    project_id = uuid.uuid4()

    async def crear():
        async with sesiones() as sesion:
            sesion.add(ProjectModel(id=project_id, name="p", use_case_type=ProjectUseCaseType.GENERATED))
            await sesion.flush()
            if plantilla is not None:
                await generated.save_template(sesion, project_id, plantilla, perfiles)
            await sesion.commit()

    asyncio.run(crear())
    return project_id


def _slug(sesiones, project_id):
    async def resolver():
        async with sesiones() as sesion:
            return await resolution.slug_for_project(sesion, project_id)

    return asyncio.run(resolver())


def _llm_falso(monkeypatch):
    llamadas = []

    async def llm(prompt, model=None, **_):
        llamadas.append((prompt, model))
        return f"texto {len(llamadas)}"

    monkeypatch.setattr(generic, "call_llm", llm)
    return llamadas


def _ejecutar(project_id, flujo):
    return asyncio.run(use_cases.Orchestrator.run(
        article_id=uuid.uuid4(), author_id=uuid.uuid4(), title="Un título", keywords=["a"],
        scientific_format="apa", flow_sequence=flujo,
        project=ProjectContext(project_id=project_id),
    ))


def test_cada_proyecto_ejecuta_su_redactor_y_no_el_de_otro(sesiones, monkeypatch):
    uno = _proyecto(sesiones, _plantilla("redactor"), {"redactor": _perfil("SOY-EL-UNO", "modelo-uno:1b")})
    dos = _proyecto(sesiones, _plantilla("redactor"), {"redactor": _perfil("SOY-EL-DOS", "modelo-dos:1b")})
    llamadas = _llm_falso(monkeypatch)

    _ejecutar(uno, ["redactor"])
    _ejecutar(dos, ["redactor"])

    assert [modelo for _, modelo in llamadas] == ["modelo-uno:1b", "modelo-dos:1b"]
    assert "SOY-EL-UNO" in llamadas[0][0] and "SOY-EL-DOS" not in llamadas[0][0]
    assert "SOY-EL-DOS" in llamadas[1][0] and "SOY-EL-UNO" not in llamadas[1][0]


def test_su_slug_y_su_plantilla_no_son_los_de_publicaciones(sesiones):
    project_id = _proyecto(sesiones, _plantilla("resumidor"), {"resumidor": _perfil("x", "m:1b")})

    slug = _slug(sesiones, project_id)

    assert slug == f"db:{project_id}"
    paquete = pipeline_templates.package(slug)
    assert [a.name for a in paquete.agents] == ["resumidor"]
    assert paquete.gate is None and paquete.graph.loops == ()


def test_dentro_de_su_ambito_no_se_ve_nada_de_otro_proyecto(sesiones):
    pipeline_templates.register()
    project_id = _proyecto(
        sesiones, _plantilla("redactor", entrypoint=REDACTOR_DE_SERIE),
        {"redactor": _perfil("PROPIO", "m:1b")},
    )
    serie = get_agent("revisor")

    with generated.scope(_slug(sesiones, project_id)):
        assert get_agent("redactor").entrypoint == REDACTOR_DE_SERIE
        assert get_agent("revisor") is None          # no lo declara
        assert profiles.find("revisor") is None      # y no toma el homónimo
        assert "PROPIO" in profiles.find("redactor").read_text(encoding="utf-8")
        assert profiles.find("citation_judge") is not None   # agente de la plataforma

    assert get_agent("revisor") is serie
    assert "PROPIO" not in profiles.find("redactor").read_text(encoding="utf-8")


def test_registrarlo_no_pisa_los_agentes_de_serie(sesiones):
    pipeline_templates.register()
    antes = get_agent("redactor")
    project_id = _proyecto(sesiones, _plantilla("redactor"), {"redactor": _perfil("x", "m:1b")})

    pipeline_templates.register_project(_slug(sesiones, project_id))

    assert get_agent("redactor") is antes


def test_sin_plantilla_la_ejecucion_falla_sin_llamar_al_modelo(sesiones, monkeypatch):
    project_id = _proyecto(sesiones)
    llamadas = _llm_falso(monkeypatch)

    with pytest.raises(generated.GeneratedTemplateError, match="no tiene plantilla"):
        _ejecutar(project_id, ["redactor"])

    assert llamadas == []


def test_una_plantilla_que_se_rompe_en_la_base_falla(sesiones, monkeypatch):
    project_id = _proyecto(sesiones, _plantilla("redactor"), {"redactor": _perfil("x", "m:1b")})
    _slug(sesiones, project_id)   # ya está en caché: la rota no debe quedar tapada

    async def romper():
        async with sesiones() as sesion:
            fila = (await sesion.execute(ProjectTemplateModel.__table__.select())).first()
            await sesion.execute(
                ProjectTemplateModel.__table__.update()
                .where(ProjectTemplateModel.id == fila.id).values(template={"version": 1}))
            await sesion.commit()

    asyncio.run(romper())
    with pytest.raises(generated.GeneratedTemplateError):
        _slug(sesiones, project_id)


@pytest.mark.parametrize("plantilla,perfiles,motivo", [
    (_plantilla("a", entrypoint="os:system"), {"a": "x"}, "no está en el catálogo"),
    (_plantilla("../../fuera"), {"../../fuera": "x"}, "nombre de agente"),
    (_plantilla("a"), {}, "falta el perfil"),
    ({**_plantilla("a"), "version": 99}, {"a": "x"}, "versión"),
])
def test_no_se_acepta_una_plantilla_no_utilizable(plantilla, perfiles, motivo):
    with pytest.raises(generated.GeneratedTemplateError, match=motivo):
        generated.build(uuid.uuid4(), plantilla, perfiles)


def test_el_tipo_generado_nunca_cae_en_publicaciones():
    with pytest.raises(generated.GeneratedTemplateError):
        resolution.slug_for_use_case(ProjectUseCaseType.GENERATED)


def test_un_proyecto_generado_no_se_crea_a_mano():
    with pytest.raises(ValidationError, match="no se puede crear a mano"):
        ProjectCreateDTO(name="x", use_case_type="generated")
