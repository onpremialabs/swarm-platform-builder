"""#788: el resultado de un flujo que termina en un agente genérico queda en el artículo."""
import asyncio
import os
import uuid

os.environ.setdefault("DEBUG", "true")
os.environ.setdefault("SECRET_KEY", "ci-secret-not-for-prod")

import pytest  # noqa: E402

from app.models import ArticleModel, ArticleStatus  # noqa: E402
from app.modules.agents.application import use_cases  # noqa: E402

ARTICULO = uuid.uuid4()


@pytest.fixture
def articulo(monkeypatch):
    """Un artículo en memoria tras una sesión falsa; recoge los eventos publicados."""
    fila = ArticleModel(id=ARTICULO, title="T", body="texto anterior", paper_html="<p>anterior</p>",
                        status=ArticleStatus.DRAFT)
    fila.eventos = []

    class Sesion:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return False

        async def execute(self, _consulta):
            class Resultado:
                def scalars(self):
                    return self

                def first(self):
                    return fila
            return Resultado()

        def add(self, _):
            pass

        async def commit(self):
            pass

    monkeypatch.setattr(use_cases, "AsyncSessionLocal", Sesion)
    monkeypatch.setattr(use_cases, "publish_event", lambda _id, evento: fila.eventos.append(evento))
    use_cases.pipeline_templates.register_project(None)
    return fila


def _guardar(flujo, **estado):
    asyncio.run(use_cases._save_generic_result(ARTICULO, {"agent_output": "resultado nuevo", **estado}, flujo))


def test_la_salida_del_ultimo_agente_propio_es_el_cuerpo(articulo):
    _guardar(["mi-uno", "mi-dos"])
    assert articulo.body == "resultado nuevo"
    assert articulo.paper_html == ""
    assert articulo.status == ArticleStatus.DRAFT


def test_tambien_si_despues_solo_va_un_revisor(articulo):
    _guardar(["mi-uno", "revisor"])
    assert articulo.body == "resultado nuevo"


@pytest.mark.parametrize("flujo", [
    ["investigador", "redactor"],
    ["mi-uno", "formateador", "publicador"],
])
def test_un_flujo_que_termina_en_un_agente_de_plantilla_no_cambia(articulo, flujo):
    _guardar(flujo)
    assert articulo.body == "texto anterior"
    assert articulo.paper_html == "<p>anterior</p>"


def test_sin_salida_no_se_borra_el_texto(articulo):
    _guardar(["mi-uno"], agent_output="   ")
    assert articulo.body == "texto anterior"


@pytest.mark.parametrize("estado", [s for s in ArticleStatus if s != ArticleStatus.DRAFT])
def test_solo_se_escribe_sobre_un_borrador(articulo, estado):
    articulo.status = estado
    _guardar(["mi-uno"])
    assert articulo.body == "texto anterior"
    assert "no está en borrador" in articulo.eventos[-1]["message"].replace("ya no", "no")


def test_al_detenerse_para_revision_humana_se_ve_el_trabajo_revisado(articulo, monkeypatch):
    bucle = use_cases.ReviewLoop(reviewer="juez", on_reject="mi-uno", max_loops=3, on_exhausted="stop")
    monkeypatch.setattr(use_cases, "_loops_for_flow", lambda *a, **k: (bucle,))
    final = {"agent_output": "lo revisado", "draft_text": "texto anterior", "approval_score": 10,
             "loop_count": 3, "coherent": False}
    assert asyncio.run(use_cases._halt_for_human_review(ARTICULO, final, ["mi-uno", "juez"]))
    assert articulo.body == "lo revisado"
    assert articulo.status == ArticleStatus.REQUIRES_HUMAN_REVIEW
