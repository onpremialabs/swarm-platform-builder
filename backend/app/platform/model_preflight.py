"""Comprobación previa de modelos Ollama antes de ejecutar el pipeline (#732).

Los perfiles `.agent.md` fijan un modelo por agente y ese modelo gana sobre
`OLLAMA_MODEL`; si no está descargado, el pipeline fallaba a mitad de la ejecución
con un 404 de Ollama. Aquí se pregunta antes (`/api/tags`) y se dice cuáles faltan.

No se sustituye ningún modelo: caer a otro cambiaría el resultado sin que nadie lo
haya elegido. Solo aplica a `LLM_PROVIDER=ollama`.

No pasa por `platform/egress.py`: la URL de Ollama sale de la configuración.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Set

import httpx

from app.platform.engine.agents import AgentSpec

logger = logging.getLogger(__name__)

TAGS_TIMEOUT_SECONDS = 5.0


@dataclass(frozen=True)
class Preflight:
    #: modelo ausente -> agentes de la secuencia que lo necesitan (bloquea).
    missing: Dict[str, List[str]] = field(default_factory=dict)
    #: avisos que no bloquean (juez de citas ausente, Ollama sin responder).
    warnings: List[str] = field(default_factory=list)

    @property
    def message(self) -> str:
        detalle = "; ".join(f"{m} ({', '.join(a)})" for m, a in self.missing.items())
        ordenes = " && ".join(f"ollama pull {m}" for m in self.missing)
        return (
            f"Faltan modelos en Ollama: {detalle}. Descárgalos con `{ordenes}` o elige un "
            "modelo instalado para esos agentes (el del agente gana sobre OLLAMA_MODEL)."
        )


def _canonical(model: str) -> str:
    """Nombre comparable: Ollama no distingue mayúsculas y sin etiqueta es `:latest`."""
    nombre = model.strip().lower()
    return nombre if ":" in nombre.rsplit("/", 1)[-1] else f"{nombre}:latest"


async def installed_ollama_models() -> Optional[Set[str]]:
    """Modelos descargados, o `None` si no se pudo preguntar a Ollama."""
    from app.core.config import settings

    try:
        async with httpx.AsyncClient(
            base_url=settings.OLLAMA_BASE_URL, timeout=TAGS_TIMEOUT_SECONDS
        ) as client:
            response = await client.get("/api/tags")
        response.raise_for_status()
        return {_canonical(m["name"]) for m in response.json().get("models", [])}
    except Exception as exc:  # noqa: BLE001 — sin respuesta no se puede afirmar nada
        logger.warning("No se pudo consultar los modelos de Ollama: %s: %s", type(exc).__name__, exc)
        return None


async def check_models(
    sequence: Sequence[str], agent_settings: Optional[dict], *,
    agents: Sequence[AgentSpec], judge: bool = False,
) -> Preflight:
    """Comprueba los modelos que resolverían los agentes de `sequence`.

    `agents`: los declarados por la plantilla del proyecto; uno que no pide `llm` ni
    `llm_stream` (el Publicador) no necesita modelo. Uno no declarado se comprueba.

    `judge`: la ejecución evalúa citas con el juez. Su ausencia avisa y no bloquea
    (el pipeline termina; las citas quedan `judge_unavailable`). Se resuelve sin
    ajustes de la ejecución, que es como lo llama hoy la compuerta del Publicador.
    """
    from app.core.config import settings
    from app.platform.llm import resolve_agent_model
    from app.platform.publication_gate.citation_judge import JUDGE_AGENT

    if settings.LLM_PROVIDER.lower() in ("anthropic", "openai"):
        return Preflight()

    sin_llm = {a.name for a in agents if not {"llm", "llm_stream"} & set(a.requires)}
    necesarios: Dict[str, List[str]] = {}
    for agente in dict.fromkeys(sequence):
        if agente not in sin_llm:
            necesarios.setdefault(resolve_agent_model(agente, agent_settings), []).append(agente)
    modelo_juez = resolve_agent_model(JUDGE_AGENT) if judge else None
    if not necesarios and modelo_juez is None:
        return Preflight()

    instalados = await installed_ollama_models()
    if instalados is None:
        return Preflight(warnings=[
            "No se pudo comprobar qué modelos hay descargados: Ollama no responde."
        ])

    avisos: List[str] = []
    if modelo_juez and _canonical(modelo_juez) not in instalados:
        avisos.append(
            f"Falta el modelo del juez de citas, {modelo_juez}: las citas quedarán sin "
            f"verificar (judge_unavailable). Descárgalo con `ollama pull {modelo_juez}`."
        )
    return Preflight(
        missing={m: a for m, a in necesarios.items() if _canonical(m) not in instalados},
        warnings=avisos,
    )
