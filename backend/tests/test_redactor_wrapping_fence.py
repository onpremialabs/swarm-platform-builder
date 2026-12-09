"""El borrador no sale envuelto en ```markdown ni con comentarios del modelo (#733)."""
import sys
from pathlib import Path

import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))

import app.platform.llm as llm  # noqa: E402
from app.core import config  # noqa: E402
from app.modules.agents.adapters import redactor  # noqa: E402
from app.platform.draft_integrity import strip_wrapping_fence  # noqa: E402

ARTICULO = (
    "# Título\n\n## Resumen\n\nResumen.\n\n## Introducción\n\nContexto.\n\n"
    "## Metodología\n\nMétodo.\n\n## Resultados\n\nHallazgos.\n\n## Discusión\n\nCierre."
)
COMENTARIO = (
    "Este borrador de artículo científico cumple con la estructura requerida, incluyendo:\n\n"
    "1. Resumen\n2. Discusión"
)
CODIGO = "```python\n# comentario\nprint(1)\n```"
SIN_ETIQUETA = "```\nsalida\n```"


@pytest.mark.parametrize("salida", [
    f"```markdown\n{ARTICULO}\n```\n\n{COMENTARIO}",       # la forma observada
    f"\n```md\n{ARTICULO}\n```\n",
    f"```\n{ARTICULO}\n```",
    f"````markdown\n{ARTICULO}\n````\n\n{COMENTARIO}",
    f"```markdown\n{ARTICULO}",                            # sin cierre
])
def test_se_quita_la_envoltura(salida):
    assert strip_wrapping_fence(salida) == ARTICULO


def test_se_quita_la_envoltura_con_saltos_crlf():
    salida = f"```markdown\n{ARTICULO}\n```\n\n{COMENTARIO}".replace("\n", "\r\n")
    assert strip_wrapping_fence(salida) == ARTICULO


@pytest.mark.parametrize("bloque", [CODIGO, SIN_ETIQUETA])
def test_los_bloques_de_codigo_del_articulo_se_conservan(bloque):
    articulo = f"{ARTICULO}\n\n{bloque}\n\nFin."
    assert strip_wrapping_fence(f"```markdown\n{articulo}\n```\n\n{COMENTARIO}") == articulo
    assert strip_wrapping_fence(f"```markdown\n{articulo}") == articulo


@pytest.mark.parametrize("texto", [
    ARTICULO,
    f"{ARTICULO}\n\n{CODIGO}\n\nFin.",
    f"{CODIGO}\n\n{ARTICULO}",
    f"{SIN_ETIQUETA}\n\n{ARTICULO}",
    f"```markdown\n# Ejemplo\n```\n\n{ARTICULO}",          # la valla no envuelve
    f"```markdown\n{ARTICULO}\n\n```\ncortado dentro de un bloque",
])
def test_sin_envoltura_clara_no_se_toca(texto):
    assert strip_wrapping_fence(texto) == texto


@pytest.mark.asyncio
async def test_el_redactor_entrega_el_borrador_limpio(monkeypatch):
    monkeypatch.setattr(config.settings, "LLM_PROVIDER", "ollama", raising=False)
    llamadas = []

    async def falso(prompt, **kwargs):
        llamadas.append(prompt)
        llm._anotar_motivo_parada("stop")
        # El comentario acaba sin punto: no debe contar como borrador truncado.
        yield f"```markdown\n{ARTICULO}\n```\n\n{COMENTARIO}"

    monkeypatch.setattr(redactor, "call_llm_stream", falso)
    res = await redactor.run_redactor({
        "title": "T", "keywords": [], "research_data": "datos", "feedback": [],
        "agent_settings": {},
    })
    assert res["draft_text"] == ARTICULO
    assert len(llamadas) == 1


# --- #741: la sección «EVIDENCIA SIN COBERTURA» no llega al paper -----------------------------
from app.platform.draft_integrity import strip_coverage_scaffold  # noqa: E402

ANDAMIAJE = "EVIDENCIA SIN COBERTURA\n\nNo se proporciona evidencia para esta sección."


@pytest.mark.parametrize("rotulo", [
    "EVIDENCIA SIN COBERTURA", "## EVIDENCIA SIN COBERTURA", "**EVIDENCIA SIN COBERTURA**",
    "## Evidence without coverage",
])
def test_se_quita_la_seccion_de_cobertura(rotulo):
    texto = f"{ARTICULO}\n\n{rotulo}\n\nNo se proporciona evidencia para esta sección."
    assert strip_coverage_scaffold(texto) == ARTICULO


def test_la_seccion_de_cobertura_en_medio_conserva_lo_siguiente():
    texto = ARTICULO.replace("## Resultados", f"{ANDAMIAJE}\n\n## Resultados")
    limpio = strip_coverage_scaffold(texto)
    assert limpio == ARTICULO


def test_sin_rotulo_no_se_toca():
    assert strip_coverage_scaffold(ARTICULO) == ARTICULO
    prosa = ARTICULO + "\n\nHay evidencia sin cobertura en algunas subpoblaciones."
    assert strip_coverage_scaffold(prosa) == prosa


@pytest.mark.asyncio
async def test_el_redactor_no_entrega_la_seccion_de_cobertura(monkeypatch):
    monkeypatch.setattr(config.settings, "LLM_PROVIDER", "ollama", raising=False)

    async def falso(prompt, **kwargs):
        llm._anotar_motivo_parada("stop")
        yield f"{ARTICULO}\n\n{ANDAMIAJE}"

    monkeypatch.setattr(redactor, "call_llm_stream", falso)
    res = await redactor.run_redactor({
        "title": "T", "keywords": [], "research_data": "datos", "feedback": [],
        "agent_settings": {},
    })
    assert res["draft_text"] == ARTICULO
    assert "SIN COBERTURA" not in res["draft_text"]
