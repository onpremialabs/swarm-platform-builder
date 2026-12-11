"""Generic agent runner: executes custom agents defined via .agent.md profiles."""
import json
import logging
import re
from pathlib import Path
from typing import Dict, Any, Optional, Tuple

import yaml

from app.platform.capabilities.binding import provider
from app.platform.capabilities.rag import LIBRARY_AGENT, fetch_agent_context, semantic_search_results
from app.platform.generator import get_catalog
from app.platform.project_context import collection_for_state
from app.platform.llm import (
    call_llm, resolve_agent_model, resolve_agent_temperature,
)
from app.platform.engine.agents import get_agent
from app.platform.projects.profiles import declared_by_project, find as find_profile

logger = logging.getLogger(__name__)

#: `role: reviewer` en el frontmatter convierte al agente en revisor: puntúa y gobierna un bucle.
REVIEWER_ROLE = "reviewer"
#: `archetype: <id>` en el frontmatter: el agente es uno del catálogo cerrado (SPEC-045).
REVIEWER_ARCHETYPE = "revisor"
#: Claves del estado en las que un arquetipo entrega un documento (catálogo, `writes`).
_DOCUMENT_KEYS = ("research_data", "draft_text")
_LIBRARY_FRAGMENTS = 8

#: Qué se le pide a cada arquetipo cuando su perfil no trae plantilla propia.
_ARCHETYPE_TASKS = {
    "recuperador": "Gather and organise the material from the knowledge base context that is relevant "
                   "to the title. Do not add facts that are not in that context; if there is none, say so.",
    "redactor": "Write the document using only the research material. Address the reviewer comments if "
                "there are any.",
    "revisor": "Evaluate the work and justify your score.",
}

_REVIEW_FORMAT = (
    "Return ONLY a JSON object with this schema:\n"
    '{"approval_score": <int between 0 and 100>, "feedback": [<list of string review comments>]}'
)

_DEFAULT_TEMPLATE = (
    "You are a specialized AI assistant called {agent_name}.\n\n"
    "Article title: {title}\n"
    "Keywords: {keywords}\n\n"
    "{context_section}"
    "Task: {task}\n\n"
    "Respond concisely and in the same language as the title."
)
#: La de un arquetipo no pide concisión: lo que entrega es el documento, no un comentario.
_ARCHETYPE_TEMPLATE = _DEFAULT_TEMPLATE.replace("Respond concisely and in", "Respond in")


def review_settings(profile: Dict[str, Any]) -> Tuple[int, int]:
    """Umbral y vueltas de un revisor: lo que declare su perfil o el valor por defecto.

    Los límites son los del control `review_loop` del catálogo. Fuera de ellos falla: un
    umbral 0 aprobaría cualquier cosa.
    """
    limits = get_catalog().controls["review_loop"].params
    values = []
    for key, name in (("review_threshold", "threshold"), ("review_max_loops", "max_loops")):
        param = limits[name]
        value = profile.get(key)
        if value is None:
            value = param.default
        if isinstance(value, bool) or not isinstance(value, int) \
                or not param.minimum <= value <= param.maximum:
            raise ValueError(
                f"'{key}' debe ser un entero entre {param.minimum} y {param.maximum} (recibido {value!r})"
            )
        values.append(value)
    return values[0], values[1]


def load_agent_profile(agent_name: str) -> Optional[Dict[str, Any]]:
    """Read and parse the .agent.md file for the given agent name, or None.

    La ruta la resuelve `platform/projects/profiles` desde los proyectos
    empaquetados (T8.4): antes se adivinaba con rutas relativas al directorio de
    trabajo, y no encontrarlas no fallaba — caía a un modelo por defecto.
    """
    filepath = find_profile(agent_name)
    if filepath is None:
        return None

    try:
        raw = filepath.read_text(encoding="utf-8")
        frontmatter: Dict[str, Any] = {}
        body = raw

        if raw.startswith("---"):
            parts = raw.split("---", 2)
            if len(parts) >= 3:
                try:
                    frontmatter = yaml.safe_load(parts[1]) or {}
                except Exception:
                    pass
                body = parts[2]

        # Sin clave `model`: cuál es el modelo de un agente **depende del proveedor
        # activo**, así que un valor estático en este diccionario es incorrecto por
        # construcción. Lo resuelve `resolve_agent_model` (SPEC-023/AC3), que lee el
        # bloque `models:` de este mismo fichero. Antes había aquí un
        # `or "llama3.2:1b"` —un id de Ollama— que con `LLM_PROVIDER=anthropic`
        # viajaba tal cual a la API de Claude.
        archetype = str(frontmatter.get("archetype") or "").strip().lower()
        role = str(frontmatter.get("role") or "").strip().lower()
        profile = {
            "name": agent_name,
            "archetype": archetype,
            "role": REVIEWER_ROLE if archetype == REVIEWER_ARCHETYPE else role,
            "review_threshold": frontmatter.get("review_threshold"),
            "review_max_loops": frontmatter.get("review_max_loops"),
            "min_sources": frontmatter.get("min_sources"),
            "temperature": frontmatter.get("temperature", 0.7),
            "prompt_template": frontmatter.get("prompt_template", "").strip(),
            "rag_enabled": frontmatter.get("rag_enabled", False),
            "graph_rag_enabled": frontmatter.get("graph_rag_enabled", False),
            "semantic_search_enabled": frontmatter.get("semantic_search_enabled", False),
            "rag_collection": frontmatter.get("rag_collection", "rag_docs"),
            "tools_enabled": frontmatter.get("tools_enabled", False),
            "tools": frontmatter.get("tools") or [],
            "body": body.strip(),
        }
        # En un proyecto generado, el cuerpo del perfil son las instrucciones del agente,
        # igual que la descripción de uno creado desde la interfaz.
        if declared_by_project(agent_name):
            profile["instructions"] = body.strip()
        return profile
    except Exception as e:
        logger.warning(f"Could not load profile for agent '{agent_name}': {e}")
        return None


def profile_from_db(row: Any) -> Dict[str, Any]:
    """Perfil de un agente creado desde la interfaz (fila de `agent_profiles`, #786).

    Sin `prompt_template`, su `content` —la descripción que escribió la persona— son las
    instrucciones del agente.
    """
    archetype = row.archetype or ""
    return {
        "name": row.slug,
        "archetype": archetype,
        "role": REVIEWER_ROLE if archetype == REVIEWER_ARCHETYPE else "",
        "review_threshold": row.review_threshold,
        "review_max_loops": row.review_max_loops,
        "temperature": row.temperature,
        "prompt_template": (row.prompt_template or "").strip(),
        "instructions": (row.content or "").strip(),
        "rag_enabled": row.rag_enabled,
        "graph_rag_enabled": row.graph_rag_enabled,
        "semantic_search_enabled": row.semantic_search_enabled,
        "rag_collection": row.rag_collection,
        "rag_doc_ids": row.rag_doc_ids or None,
        "body": row.content or "",
    }


def _render_template(
    template: str, agent_name: str, state: Dict[str, Any], rag_context: str, task: str = "",
) -> str:
    """Substitute template variables with values from AgentState."""
    context_section = f"### Context from knowledge base:\n{rag_context}\n\n" if rag_context else ""

    variables = {
        "agent_name": agent_name,
        "task": task or "Process the article content and produce a useful output.",
        "title": state.get("title", ""),
        "keywords": ", ".join(state.get("keywords") or []),
        "research_data": state.get("research_data", ""),
        "draft_text": state.get("draft_text", ""),
        "feedback": "\n".join(f"- {f}" for f in (state.get("feedback") or [])),
        "scientific_format": state.get("scientific_format", "apa"),
        "context": rag_context,
        "context_section": context_section,
        "agent_output": state.get("agent_output", ""),
    }

    try:
        return template.format(**variables)
    except (KeyError, ValueError, IndexError) as e:
        # La plantilla la escribe una persona: una llave suelta no debe tumbar la ejecución.
        logger.warning(f"Unknown template variable {e} in agent '{agent_name}' — using as-is")
        return template


def _work_under_review(agent_name: str, state: Dict[str, Any]) -> str:
    """Lo que un revisor evalúa: lo que dejó el agente anterior del flujo.

    Un agente registrado en el motor (los de una plantilla) escribe en `draft_text` o
    `research_data`; uno genérico, en `agent_output`.
    """
    flow = list(state.get("flow_sequence") or [])
    position = flow.index(agent_name) if agent_name in flow else 0
    if position and get_agent(flow[position - 1]) is not None:
        return state.get("draft_text") or state.get("research_data") or ""
    return state.get("agent_output") or state.get("draft_text") or ""


def _with_inputs(
    prompt: str, template: str, agent_name: str, state: Dict[str, Any], reviewer: bool,
    reads: Tuple[str, ...] = (),
) -> str:
    """Añade al prompt lo que viene de otros agentes y la plantilla no pide por su nombre (#784)."""
    sections = []
    if reviewer:
        work = _work_under_review(agent_name, state)
        if not work.strip():
            raise RuntimeError(f"El revisor '{agent_name}' no tiene ningún trabajo que evaluar")
        if work not in prompt:
            sections.append(f"### Work to review:\n{work}")
        sections.append(_REVIEW_FORMAT)
    else:
        previous = state.get("agent_output") or ""
        research = (state.get("research_data") or "") if "research_data" in reads else ""
        if research:
            if "{research_data}" not in template:
                sections.append(f"### Research material:\n{research}")
            if previous == research:
                previous = ""  # es lo mismo: no se manda dos veces
        if previous and "{agent_output}" not in template:
            sections.append(f"### Output of the previous step:\n{previous}")
        # Los comentarios solo se piden atender si la última revisión no aprobó.
        feedback = state.get("feedback") or []
        if feedback and state.get("coherent") is False and "{feedback}" not in template:
            comments = "\n".join(f"- {f}" for f in feedback)
            sections.append(f"### Reviewer comments to address:\n{comments}")
    return "\n\n".join([prompt, *sections])


def _review_result(
    agent_name: str, response: str, state: Dict[str, Any], threshold: int,
) -> Dict[str, Any]:
    """Estado que deja un revisor. Sin una puntuación legible falla: nunca se da por aprobado."""
    match = re.search(r"\{.*\}", response, re.DOTALL)
    try:
        data = json.loads(match.group(0)) if match else {}
    except json.JSONDecodeError:
        data = {}
    score = data.get("approval_score")
    if isinstance(score, bool) or not isinstance(score, (int, float)) or not 0 <= score <= 100:
        raise RuntimeError(
            f"El revisor '{agent_name}' no devolvió una puntuación válida (approval_score de 0 a 100)"
        )
    feedback = data.get("feedback") or []
    if not isinstance(feedback, list):
        feedback = [feedback]
    approved = score >= threshold
    loop_count = state.get("loop_count") or 0
    return {
        "approval_score": int(score),
        "feedback": [str(f) for f in feedback],
        "coherent": approved,
        "loop_count": loop_count if approved else loop_count + 1,
        "review_status": "ok",
        "user_decision": None,
        "hitl": None,
    }


async def _search_library(
    agent_name: str, state: Dict[str, Any], collection: str, doc_ids: Optional[list],
) -> Tuple[str, int]:
    """Fragmentos de la biblioteca del proyecto sobre el título y las palabras clave.

    Devuelve el material y de cuántos documentos distintos sale.
    """
    from app.core.config import settings

    query = " ".join([state.get("title") or "", *(state.get("keywords") or [])]).strip()
    search = provider(state, "rag_results", semantic_search_results)
    results = await search(
        query=query or "research",
        qdrant_url=settings.QDRANT_URL,
        collection=collection,
        agent_name=[agent_name, LIBRARY_AGENT],
        ollama_base_url=settings.OLLAMA_BASE_URL,
        embedding_model=settings.OLLAMA_EMBED_MODEL,
        limit=_LIBRARY_FRAGMENTS,
        api_key=settings.QDRANT_API_KEY,
        doc_ids=doc_ids,
    ) or []
    found = [r for r in results if r.get("text")]
    documents = {r.get("doc_id") or r.get("doc_title") or r.get("filename") for r in found}
    context = "\n\n---\n\n".join(
        f"[{r.get('doc_title') or r.get('filename') or 'documento'}]\n{r['text']}"
        for r in found
    )
    return context, len(documents)


def _abstention(agent_name: str, found: int, minimum: int) -> Dict[str, Any]:
    """Estado de un recuperador sin fuentes suficientes: el motor detiene el flujo."""
    message = (
        f"'{agent_name}' encontró {found} documento(s) relevantes en la biblioteca del proyecto "
        f"y se necesitan {minimum}. No se escribe nada sin fuentes: añade documentos y vuelve a "
        "ejecutar."
    )
    return {
        "research_data": "",
        "abstained": True,
        "abstention": {
            "reason": "insufficient_sources",
            "message": message,
            "verified_sources": found,
            "min_sources": minimum,
        },
    }


async def run_generic_agent(
    agent_name: str, state: Dict[str, Any], profile: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Execute a custom agent from `profile` (a project agent stored in the
    database) or else its .agent.md file, rendering its
    prompt_template with the current state, calling the LLM, and returning
    the result under the 'agent_output' key, which the next agent receives.
    A profile with `role: reviewer` returns a score and feedback instead.

    A profile with `archetype:` is an agent from the closed catalog (SPEC-045): it
    also delivers its work under the key the catalog declares (`research_data`,
    `draft_text`) and receives what it declares it reads. The retriever searches
    the project library.

    Also injects RAG context if rag_enabled is set in the profile.

    Raises if the LLM call fails or returns nothing: an error is never
    passed on as if it were the agent's work.
    """
    from app.core.config import settings  # imported here to avoid circular imports

    profile = profile or load_agent_profile(agent_name)
    log = state.get("_log") or (lambda msg, level="info": None)

    if not profile:
        logger.warning(f"No profile found for '{agent_name}', running with defaults")
        profile = {
            "name": agent_name,
            "temperature": 0.7,
            "prompt_template": "",
            "rag_enabled": False,
            "rag_collection": settings.QDRANT_COLLECTION,
            "body": "",
        }

    archetype = None
    if profile.get("archetype"):
        archetype = get_catalog().archetypes.get(profile["archetype"])
        if archetype is None:
            raise RuntimeError(
                f"El agente '{agent_name}' declara un arquetipo que no está en el catálogo: "
                f"'{profile['archetype']}'"
            )
    searches_library = archetype is not None and "rag_results" in archetype.capabilities

    # Fetch RAG context if enabled
    agent_cfg = state.get("agent_settings", {}).get(agent_name, {})
    rag_enabled = agent_cfg.get("rag_enabled") if agent_cfg.get("rag_enabled") is not None else profile.get("rag_enabled", False)
    graph_rag_enabled = agent_cfg.get("graph_rag_enabled") if agent_cfg.get("graph_rag_enabled") is not None else profile.get("graph_rag_enabled", False)
    semantic_search_enabled = agent_cfg.get("semantic_search_enabled") if agent_cfg.get("semantic_search_enabled") is not None else profile.get("semantic_search_enabled", False)
    rag_bucket = agent_cfg.get("rag_collection") or profile.get("rag_collection", settings.QDRANT_COLLECTION)
    rag_collection = collection_for_state(state, rag_bucket)
    rag_doc_ids = agent_cfg.get("rag_doc_ids") or profile.get("rag_doc_ids") or None

    rag_context = ""
    if searches_library:
        log(f"🔎 Buscando en la biblioteca del proyecto (colección '{rag_collection}')...")
        rag_context, documents = await _search_library(agent_name, state, rag_collection, rag_doc_ids)
        # Control `source_abstention` de un proyecto generado (SPEC-045): sin llamar al modelo.
        minimum = profile.get("min_sources")
        if minimum and documents < minimum:
            result = _abstention(agent_name, documents, minimum)
            log(f"⛔ {result['abstention']['message']}", "warning")
            return result
        if rag_context:
            log(f"✅ Biblioteca: {len(rag_context.split())} palabras de material encontradas.")
        else:
            log("⚠️ La biblioteca del proyecto no devolvió material.", "warning")
    elif rag_enabled:
        if graph_rag_enabled:
            log(f"🕸️ Buscando contexto mediante Graph RAG en colección '{rag_collection}'...")
            from app.platform.capabilities.rag import graph_rag_search_context
            title = state.get("title") or ""
            keywords = state.get("keywords") or []
            title_words = [w.strip(".,;:?!()[]") for w in title.split() if len(w) > 3] if title else []
            kw_words = [k for k in keywords if k.lower() not in {w.lower() for w in title_words}]
            combined_terms = title_words + kw_words
            query_str = " ".join(combined_terms) if combined_terms else "scientific research"

            rag_context = await graph_rag_search_context(
                query=query_str,
                qdrant_url=settings.QDRANT_URL,
                collection=rag_collection,
                agent_name=agent_name,
                ollama_base_url=settings.OLLAMA_BASE_URL,
                embedding_model=settings.OLLAMA_EMBED_MODEL,
                limit=5,
                api_key=settings.QDRANT_API_KEY,
                doc_ids=rag_doc_ids,
            )
        elif semantic_search_enabled:
            log(f"🔎 Buscando contexto mediante Búsqueda Semántica en colección '{rag_collection}'...")
            from app.platform.capabilities.rag import semantic_search_context
            title = state.get("title") or ""
            keywords = state.get("keywords") or []
            title_words = [w.strip(".,;:?!()[]") for w in title.split() if len(w) > 3] if title else []
            kw_words = [k for k in keywords if k.lower() not in {w.lower() for w in title_words}]
            combined_terms = title_words + kw_words
            query_str = " ".join(combined_terms) if combined_terms else "scientific research"

            rag_context = await semantic_search_context(
                query=query_str,
                qdrant_url=settings.QDRANT_URL,
                collection=rag_collection,
                agent_name=agent_name,
                ollama_base_url=settings.OLLAMA_BASE_URL,
                embedding_model=settings.OLLAMA_EMBED_MODEL,
                limit=5,
                api_key=settings.QDRANT_API_KEY,
                doc_ids=rag_doc_ids,
            )
        else:
            log(f"🔎 Buscando contexto RAG estándar en colección '{rag_collection}'...")
            rag_context = await fetch_agent_context(
                qdrant_url=settings.QDRANT_URL,
                collection=rag_collection,
                agent_name=agent_name,
                api_key=settings.QDRANT_API_KEY,
            )

        if rag_context:
            log(f"✅ RAG: {len(rag_context.split())} palabras de contexto encontradas.")
        else:
            log("ℹ️ RAG no devolvió contexto para este agente.")

    # Build the prompt
    own_template = agent_cfg.get("prompt_template") or profile["prompt_template"]
    template = own_template or (_ARCHETYPE_TEMPLATE if archetype else _DEFAULT_TEMPLATE)
    task = _ARCHETYPE_TASKS.get(archetype.id, "") if archetype else ""
    prompt = _render_template(template, agent_name, state, rag_context, task)
    if not own_template and profile.get("instructions"):
        prompt = f"{profile['instructions']}\n\n{prompt}"
    reviewer = profile.get("role") == REVIEWER_ROLE
    prompt = _with_inputs(prompt, template, agent_name, state, reviewer,
                          archetype.reads if archetype else ())

    # Misma cascada que los agentes del núcleo (SPEC-023/AC3):
    # `agent_settings.model` → `models[<proveedor>]` del `.agent.md` → `model`
    # legado **si su namespace coincide** → default del proveedor. Un agente custom
    # quedaba fuera de esto y mandaba su `model:` de Ollama a cualquier proveedor.
    model = resolve_agent_model(agent_name, state.get("agent_settings"))
    # Un agente custom declara su `temperature` en el `.agent.md` igual que los
    # del núcleo; hasta ahora se leía y se descartaba.
    temperature = resolve_agent_temperature(agent_name, state.get("agent_settings"))
    log(f"🤖 Modelo: {model}")

    # ── Standard (no tools) path ─────────────────────────────────────────
    log("⏳ Generando respuesta...")
    output_text = await call_llm(
        prompt, model=model, timeout=300.0, temperature=temperature,
    )
    if not (output_text or "").strip():
        raise RuntimeError(f"El LLM devolvió una respuesta vacía para el agente '{agent_name}'")

    if reviewer:
        threshold, _max_loops = review_settings(profile)
        result = _review_result(agent_name, output_text, state, threshold)
        log(f"👁️ Puntuación: {result['approval_score']}/100 (mínimo {threshold})")
        return result

    log(f"✅ Respuesta generada ({len(output_text.split())} palabras).")
    result = {"agent_output": output_text}
    if archetype:
        result.update({key: output_text for key in archetype.writes if key in _DOCUMENT_KEYS})
    return result
