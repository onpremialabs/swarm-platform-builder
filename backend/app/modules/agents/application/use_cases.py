import asyncio
import functools
import inspect
import logging
import datetime
import re
import time
import uuid
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple

from sqlalchemy import select
from langgraph.checkpoint.memory import InMemorySaver

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.core.logging_config import request_id_ctx
from app.platform import explainability
from app.platform import llm as llm_dispatcher
from app.platform.llm import TransientLLMError, resolve_agent_model
from app.platform.project_context import ProjectContext
from app.platform.manuscript_metadata import strip_llm_metadata
from app.models import (
    AgentProfileModel, AgentRunModel, AgentRunStepModel, ArticleModel, ArticleStatus,
)
from app.modules.agents.domain.entities import AgentState
from app.modules.agents.domain import pipeline_templates
from app.platform.projects import generated, profiles as project_profiles
from app.platform.projects.resolution import slug_for_project_id, slug_from_state
from app.platform.engine.agents import (
    MODO_CAPACIDADES, bundle_for, get_agent, resolve_runner, uses_llm,
)
from app.platform.capabilities.binding import CLAVE_ESTADO as CLAVE_CAPACIDADES
from app.platform.engine.graph import GraphSpec, build_graph
from app.platform.engine.routing import (
    NO_RESPONSE, ReviewLoop, make_review_router, next_after, review_exhausted,
)
from app.modules.agents.adapters.generic import (
    REVIEWER_ROLE, run_generic_agent, load_agent_profile, profile_from_db, review_settings,
)
from app.platform.bus import get_bus
from app.platform.metrics import current_agent_ctx, observe_agent_run
from app.platform.tracing import record_error, span

logger = logging.getLogger(__name__)

# Registro de tareas del pipeline: article_id -> asyncio.Task.
#
# **Sigue siendo local al worker** y no puede dejar de serlo: un `asyncio.Task` es
# el manejador de una corrutina viva, no un dato serializable. Lo que sí cruza
# procesos es la *señal* de cancelación, que viaja por el bus (SPEC-018/T4.3): el
# worker dueño de la tarea registra un handler y la cancela cuando llega.
active_tasks: Dict[uuid.UUID, asyncio.Task] = {}

# LangGraph checkpointer: persists the graph state after every completed node so a
# failed pipeline can be resumed from the last successful step instead of restarting.
# Keyed by thread_id == str(article_id). In-memory: survives transient agent errors
# (e.g. Ollama momentarily unreachable) while the backend process keeps running.
#
# **Sigue siendo por proceso, también con Redis (T4.3).** El bus comparte eventos,
# decisiones y tickets, pero no esto: si una reanudación cae en un worker distinto
# del que guardó el checkpoint, no lo encuentra y el pipeline empieza de cero. Para
# que `resume` funcione entre workers hace falta un saver compartido
# (`langgraph-checkpoint-redis` o el de Postgres), que es cambio aparte.
_pipeline_checkpointer = InMemorySaver()


def _thread_config(article_id: uuid.UUID) -> Dict[str, Any]:
    """Build the LangGraph config that scopes checkpoints to a single article run."""
    return {"configurable": {"thread_id": str(article_id)}}


async def has_pipeline_checkpoint(article_id: uuid.UUID) -> bool:
    """Return True if a resumable checkpoint exists for this article's pipeline."""
    try:
        tuple_ = await _pipeline_checkpointer.aget_tuple(_thread_config(article_id))
        return tuple_ is not None
    except Exception:
        return False

# Tiempo máximo que el pipeline espera a una persona antes de darlo por «sin respuesta».
_DECISION_TIMEOUT = 900.0  # 15 minutes


async def request_user_decision(article_id: uuid.UUID, payload: Dict[str, Any]) -> Dict[str, Any]:
    """Pause the pipeline and ask the user for a decision.

    Emits an ``await_decision`` SSE event and blocks until a person responds via
    ``submit_user_decision`` or the timeout elapses. Devuelve ``{decision, by, at}``:
    al vencer el tiempo, ``decision`` es ``NO_RESPONSE`` —**nunca** «continue»— y no hay
    ``by``; solo una decisión explícita de una persona salta la revisión (SPEC-036/AC9).
    """
    bus = get_bus()
    async with bus.awaiting_decision(article_id) as future:
        publish_event(article_id, {"type": "await_decision", **payload})
        try:
            resultado = await asyncio.wait_for(future, timeout=_DECISION_TIMEOUT)
        except asyncio.TimeoutError:
            logger.info("User decision timed out for article %s — sin respuesta, no se continúa", article_id)
            publish_event(article_id, {"type": "decision_resolved", "decision": NO_RESPONSE, "timed_out": True})
            return {"decision": NO_RESPONSE, "by": None, "at": datetime.datetime.now(datetime.timezone.utc).isoformat()}
    if isinstance(resultado, dict):
        return {"decision": resultado.get("decision"), "by": resultado.get("by"), "at": resultado.get("at")}
    return {"decision": resultado, "by": None, "at": None}


async def submit_user_decision(article_id: uuid.UUID, decision: str, by: Optional[str] = None) -> bool:
    """Entregar una decisión pendiente. `True` si había alguien esperándola.

    Puede resolverla un worker distinto del que ejecuta el pipeline: el bus lleva el
    valor hasta el `Future` que espera, esté donde esté (SPEC-018/T4.3). `by` es la
    persona que decide; con ella queda además el instante, para la traza (SPEC-036/AC9).
    """
    cuando = datetime.datetime.now(datetime.timezone.utc).isoformat()
    entregada = await get_bus().submit_decision(article_id, decision, by=by, at=cuando)
    if entregada:
        publish_event(article_id, {"type": "decision_resolved", "decision": decision, "by": by, "at": cuando})
    return entregada

# In-memory log buffer: article_id -> list of formatted log lines
_log_buffers: Dict[uuid.UUID, List[str]] = {}

# Logs output directory (relative to CWD, i.e. backend/)
_LOGS_DIR = Path("logs")


def _sanitize_filename(text: str) -> str:
    """Convert arbitrary text to a safe filename component."""
    text = text.strip()
    # Replace spaces and separators with underscores
    text = re.sub(r"[\s/\\:*?\"<>|]+", "_", text)
    # Keep only alphanumeric, underscores, and hyphens
    text = re.sub(r"[^\w\-]", "", text)
    return text[:60] or "pipeline"


def _flush_log_file(article_id: uuid.UUID, title: str) -> None:
    """Write the accumulated log buffer for an article to a file in the logs/ directory."""
    lines = _log_buffers.pop(article_id, [])
    if not lines:
        return
    try:
        _LOGS_DIR.mkdir(parents=True, exist_ok=True)
        date_str = datetime.datetime.now().strftime("%Y-%m-%d_%H%M%S")
        safe_title = _sanitize_filename(title)
        filename = _LOGS_DIR / f"log_{safe_title}_{date_str}.txt"
        content = "\n".join(lines)
        filename.write_text(content, encoding="utf-8")
        logger.info("Pipeline log saved to %s", filename)
    except Exception as exc:
        logger.warning("Could not write pipeline log file: %s", exc)


# Generated by GitHub Copilot
def publish_event(article_id: uuid.UUID, event: dict) -> None:
    """Push an SSE event dict to all queues subscribed to the given article_id.
    Log-type events are also appended to the in-memory buffer for file persistence.
    """
    # Buffer log lines for file output
    ev_type = event.get("type")
    if ev_type == "log":
        ts = datetime.datetime.now().strftime("%H:%M:%S")
        agent = event.get("agent", "pipeline")
        msg = event.get("message", "")
        level = (event.get("level") or "info").upper()
        _log_buffers.setdefault(article_id, []).append(
            f"[{ts}] [{level}] [{agent}] {msg}"
        )
    elif ev_type == "agent_error":
        ts = datetime.datetime.now().strftime("%H:%M:%S")
        agent = event.get("agent", "?")
        err = event.get("error", "")
        _log_buffers.setdefault(article_id, []).append(
            f"[{ts}] [ERROR] [{agent}] ✗ {err}"
        )

    # El bus decide si esto es entrega en proceso o un pub/sub que llega a todos
    # los workers (SPEC-018/T4.3). Sigue siendo síncrono porque los agentes emiten
    # tokens desde callbacks que no pueden hacer await.
    get_bus().publish_nowait(article_id, event)


async def log_run_start(
    agent_name: str,
    article_id: uuid.UUID,
    author_id: uuid.UUID,
    input_payload: dict,
) -> uuid.UUID:
    """Persist an AgentRun record with status 'running' and return its run_id."""
    try:
        async with AsyncSessionLocal() as session:
            run = AgentRunModel(
                agent_name=agent_name,
                article_id=article_id,
                author_id=author_id,
                status="running",
                input_payload=input_payload,
                started_at=datetime.datetime.now(datetime.timezone.utc),
            )
            session.add(run)
            await session.commit()
            await session.refresh(run)
            return run.run_id
    except Exception as e:
        logger.error(f"Error logging run start for {agent_name}: {str(e)}")
        return uuid.uuid4()


async def log_run_end(
    run_id: uuid.UUID,
    output_payload: dict,
    status: str,
    error_message: str = None,
) -> None:
    """Update an existing AgentRun record with the final status and output."""
    try:
        async with AsyncSessionLocal() as session:
            stmt = select(AgentRunModel).where(AgentRunModel.run_id == run_id)
            res = await session.execute(stmt)
            run = res.scalars().first()
            if run:
                run.output_payload = output_payload or {}
                run.status = status
                run.error_message = error_message
                run.finished_at = datetime.datetime.now(datetime.timezone.utc)
                session.add(run)
                await session.commit()
    except Exception as e:
        logger.error(f"Error logging run end for run {run_id}: {str(e)}")


async def _hash_anterior(session, article_id, step_index: int) -> str | None:
    """Hash del paso anterior de la **misma** ejecución (SPEC-029 / T17.2 / AC4).

    `step_index == 0` abre ejecución —el mismo criterio que `group_executions`—,
    así que ancla en vez de enlazar con la ejecución previa del artículo. Una
    reanudación no reinicia el índice y por tanto continúa la cadena, que es
    justo lo que AC7 pide para no dar falso positivo.
    """
    if step_index == 0 or article_id is None:
        return None
    fila = (await session.execute(
        select(AgentRunStepModel.content_hash)
        .where(AgentRunStepModel.article_id == article_id)
        .order_by(AgentRunStepModel.created_at.desc(),
                  AgentRunStepModel.step_index.desc(),
                  AgentRunStepModel.id.desc())
        .limit(1)
    )).first()
    return fila[0] if fila else None


async def log_run_step(**campos) -> None:
    """Persiste un paso de la traza de explicabilidad (SPEC-014 / T9.1 / AC1).

    Sesión propia y `try/except`: la traza es observabilidad, y un fallo al
    guardarla no puede tumbar el pipeline que describe. Se registra en el log —a
    nivel WARNING, no en silencio— porque una traza que se pierde sin avisar es
    peor que no tenerla: da confianza infundada.
    """
    try:
        async with AsyncSessionLocal() as session:
            prev = await _hash_anterior(
                session, campos.get("article_id"), campos.get("step_index") or 0)
            campos["prev_hash"] = prev
            campos["hash_version"] = explainability.CANON_VERSION
            campos["content_hash"] = explainability.compute_hash(campos, prev)
            session.add(AgentRunStepModel(**campos))
            await session.commit()
    except Exception as error:
        logger.warning(
            "No se pudo persistir el paso de traza de '%s': %s",
            campos.get("agent_name"), error,
        )


#: Cuánto espera la cancelación a que Ollama confirme la descarga (#509/AC3). El
#: propio `unload_model` ya corta antes; esto es el techo por si se quedara colgado.
UNLOAD_WAIT_SECONDS = 6.0


async def _release_model_after_cancel(agent_name: str, model: Optional[str]) -> None:
    """Pide a Ollama que suelte el modelo del agente cancelado (#509).

    Mejor-esfuerzo (AC3): liberar memoria no puede impedir que la cancelación se
    complete, así que cualquier fallo se registra con su motivo y se sigue. Sin
    modelo (agente sin LLM, como el Publicador) no hay nada que liberar; con un
    proveedor remoto `unload_model` ya no hace nada (AC4).

    La descarga corre en una **tarea aparte**: la actual está cancelada y su
    contador de cancelaciones pendientes puede confundir a los temporizadores del
    cliente HTTP. `shield` hace que, si llega una segunda cancelación mientras se
    espera, la petición de descarga termine igualmente.
    """
    if not model:
        return
    try:
        descarga = asyncio.ensure_future(llm_dispatcher.unload_model(model))
        liberado = await asyncio.wait_for(asyncio.shield(descarga), UNLOAD_WAIT_SECONDS)
    except asyncio.TimeoutError:
        logger.warning(
            "Cancelación de '%s': Ollama no confirmó la descarga de '%s' en %.0fs",
            agent_name, model, UNLOAD_WAIT_SECONDS,
        )
        return
    except Exception as error:  # noqa: BLE001 — mejor-esfuerzo
        logger.warning(
            "Cancelación de '%s': no se pudo descargar '%s': %s", agent_name, model, error,
        )
        return
    if liberado:
        logger.info("Cancelación de '%s': modelo '%s' liberado", agent_name, model)


def make_node_wrapper(agent_name: str, run_fn):
    """
    Return an async LangGraph node function that wraps run_fn with logging,
    SSE event emission, and step-index tracking.
    """
    async def wrapper(state: AgentState) -> Dict[str, Any]:
        article_id = state.get("article_id")
        author_id = state.get("author_id")

        # Etiquetar las llamadas al LLM con el agente en curso (SPEC-019/T5.2).
        # Aquí y no en `call_llm`: este wrapper es el único punto por el que pasan
        # **todos** los agentes, incluidos los dinámicos de `.agent.md`, así que uno
        # nuevo queda etiquetado sin tocar nada.
        _token_agente = current_agent_ctx.set(agent_name)
        _inicio_agente = time.perf_counter()
        _estado_agente = "error"
        # Span por paso de agente (SPEC-019/T5.3/AC3). Cuelga del span del pipeline
        # porque comparten contexto de ejecución, así que la traza sale anidada sin
        # que haya que pasar padres a mano.
        _span_ctx = span(
            f"agent.{agent_name}",
            **{"agent.name": agent_name, "article.id": str(article_id)},
        )
        _span_agente = _span_ctx.__enter__()

        input_data = {
            "title": state.get("title"),
            "keywords": state.get("keywords"),
            "scientific_format": state.get("scientific_format"),
            "current_step_index": state.get("current_step_index", 0),
            "loop_count": state.get("loop_count", 0),
        }
        # La ejecución se liga al plan que la lanzó (T31.5). Va en el `input_payload` de
        # `agent_runs` y no en `agent_run_steps`: un paso nuevo rompería `group_executions`.
        if state.get("plan_id"):
            input_data["plan_id"] = str(state["plan_id"])
        if state.get("paper_type"):
            input_data["paper_type"] = state["paper_type"]

        def log_fn(message: str, level: str = "info") -> None:
            """Emit a detailed SSE log event for this agent's execution."""
            publish_event(article_id, {"type": "log", "agent": agent_name, "message": message, "level": level})

        def emit_token_fn(token: str) -> None:
            """Emit a word-by-word token SSE event for visual typing."""
            publish_event(article_id, {"type": "token", "agent": agent_name, "token": token})

        async def request_decision_fn(payload: Dict[str, Any]) -> str:
            """Pause this node and await a user decision (human-in-the-loop)."""
            return await request_user_decision(article_id, payload)

        publish_event(article_id, {"type": "agent_start", "agent": agent_name})

        run_id = await log_run_start(agent_name, article_id, author_id, input_data)

        # Inject log_fn, emit_token_fn and request_decision_fn into state so
        # adapters can emit SSE events and pause for user input.
        enriched_state = dict(state)
        enriched_state["_log"] = log_fn
        enriched_state["_emit_token"] = emit_token_fn
        # Una ejecución por plan es ininterrumpida (SPEC-043/AC8): sin canal de decisión no
        # hay `await_decision`, y quien lo pide cae en su rama «sin canal».
        if not state.get("unattended"):
            enriched_state["_request_decision"] = request_decision_fn
        # La ejecución en curso, para que quien persista un informe lo ligue a ella.
        enriched_state["_run_id"] = run_id

        # Capacidades del agente (SPEC-013/T8.3/AC8). Con el flag en
        # `capabilities` se resuelven desde el registro y el agente las usa en
        # lugar de sus imports; con el flag en `adapters` no se inyecta nada y el
        # agente sigue el camino de siempre. Los dos deben dar el mismo
        # resultado: eso es lo que comprueba el test de paridad.
        if settings.AGENT_ENGINE == MODO_CAPACIDADES:
            bundle = bundle_for(agent_name)
            if bundle is not None:
                enriched_state[CLAVE_CAPACIDADES] = bundle

        # Acumulador de la traza: la capacidad de RAG y el dispatcher del LLM
        # anotan aquí lo que solo ellos saben (SPEC-014/T9.1).
        _traza = explainability.collecting()
        _acumulador = _traza.__enter__()
        _paso_comun = {
            "run_id": run_id,
            "article_id": article_id,
            "project_id": state.get("project_id"),
            "correlation_id": request_id_ctx.get(),
            "agent_name": agent_name,
            "step_index": state.get("current_step_index", 0),
            "iteration": state.get("loop_count", 0),
            # Sin capacidad de LLM declarada no hay modelo: antes se resolvía uno para
            # todos y la traza decía que el Publicador usaba un modelo (SPEC-032/AC9).
            "model": (
                resolve_agent_model(agent_name, state.get("agent_settings"))
                if uses_llm(agent_name) else None
            ),
            "params": explainability.params_of(agent_name, state),
            "input_digest": explainability.input_digest(state),
        }

        try:
            res = await run_fn(enriched_state)
            # SPEC-034/AC13: un agente que se abstiene no «completó»: el flujo se detiene aquí
            # y la ejecución queda con su propio estado terminal, distinto de completed/failed.
            _estado_paso = explainability.STATUS_ABSTAINED if res.get("abstained") else "completed"
            await log_run_end(run_id, res, _estado_paso)
            _estado_agente = _estado_paso
            await log_run_step(
                **_paso_comun,
                status=_estado_paso,
                output_text=explainability.output_text(res),
                rag_sources=_acumulador.rag_sources,
                searches=_acumulador.searches,
                tokens_in=_acumulador.tokens_in,
                tokens_out=_acumulador.tokens_out,
                latency_ms=(time.perf_counter() - _inicio_agente) * 1000,
                decision=explainability.with_prompt_budget(
                    explainability.with_truncations(
                        explainability.decision_of(res), _acumulador.truncations),
                    _acumulador.prompt_budget),
                rationale=explainability.rationale_of(res),
            )

            end_event: Dict[str, Any] = {"type": "agent_end", "agent": agent_name, "output": res}
            if res.get("draft_text"):
                end_event["draft_text"] = res["draft_text"]
            if res.get("formatted_text"):
                end_event["formatted_text"] = res["formatted_text"]

            publish_event(article_id, end_event)

            # SPEC-046/AC10: secciones sin evidencia y con qué buscar candidatos verificados.
            oferta = (res.get("research_coverage") or {}).get("search_offer")
            if oferta:
                publish_event(article_id, {
                    "type": "coverage_gap", "agent": agent_name, "sections": oferta,
                })

            # SPEC-032/AC14: la compuerta bloqueó; se avisa aparte del fin del agente.
            if res.get("gate_failed"):
                publish_event(article_id, {
                    "type": "gate_failed",
                    "agent": agent_name,
                    "blockers": res.get("gate_blockers", []),
                })

            # SPEC-034/AC7: el agente se abstuvo por falta de evidencia verificada. El motor
            # ya detiene el flujo; aquí se le dice a la persona qué falta, además del `log`.
            if res.get("abstained"):
                abstencion = res.get("abstention") or {}
                publish_event(article_id, {
                    "type": "abstained",
                    "agent": agent_name,
                    "message": abstencion.get("message"),
                    "verified_sources": abstencion.get("verified_sources"),
                    "min_sources": abstencion.get("min_sources"),
                    "reason": abstencion.get("reason"),
                })

            res["current_step_index"] = state.get("current_step_index", 0) + 1
            return res
        except asyncio.CancelledError:
            # Cancelación pedida por la persona (#509). Lo primero es liberar el
            # modelo: el `keep_alive=0` que manda cada agente se aplica al acabar la
            # petición, y la que se acaba de abandonar a mitad de stream no acaba.
            await _release_model_after_cancel(agent_name, _paso_comun["model"])
            await log_run_end(run_id, {}, "cancelled", error_message="Cancelado por el usuario")
            # AC1 de T9.1: la traza existe también cuando el paso «se cancela».
            await log_run_step(
                **_paso_comun,
                status="cancelled",
                error_message="Cancelado por el usuario",
                rag_sources=_acumulador.rag_sources,
                searches=_acumulador.searches,
                tokens_in=_acumulador.tokens_in,
                tokens_out=_acumulador.tokens_out,
                latency_ms=(time.perf_counter() - _inicio_agente) * 1000,
            )
            _estado_agente = "cancelled"
            raise
        except Exception as e:
            logger.error(f"Error executing agent {agent_name}: {str(e)}")
            await log_run_end(run_id, {}, "failed", error_message=str(e))
            # También se traza el fallo: AC1 pide la traza «cuando termina **o se
            # cancela**», y un paso que revienta es justo el que hay que explicar.
            await log_run_step(
                **_paso_comun,
                status="failed",
                error_message=str(e),
                decision=explainability.with_prompt_budget(
                    explainability.with_truncations(None, _acumulador.truncations),
                    _acumulador.prompt_budget),
                rag_sources=_acumulador.rag_sources,
                searches=_acumulador.searches,
                tokens_in=_acumulador.tokens_in,
                tokens_out=_acumulador.tokens_out,
                latency_ms=(time.perf_counter() - _inicio_agente) * 1000,
            )
            record_error(_span_agente, e)
            publish_event(article_id, {"type": "agent_error", "agent": agent_name, "error": str(e)})
            publish_event(article_id, {"type": "log", "agent": agent_name, "message": f"✗ {agent_name} falló: {str(e)}", "level": "error"})
            raise
        finally:
            observe_agent_run(agent_name, time.perf_counter() - _inicio_agente, _estado_agente)
            current_agent_ctx.reset(_token_agente)
            _traza.__exit__(None, None, None)
            _span_ctx.__exit__(None, None, None)

    return wrapper


#: Compatibilidad: el bucle de revisión es un dato de la plantilla del proyecto
#: (`template.yaml`) y el enrutado lo fabrica el motor. Se mantienen estos nombres
#: porque hay código y tests que los importan, pero delegan.
MAX_REVIEW_LOOPS = pipeline_templates.review_loop().max_loops


def _next_after_revisor(flow: List[str]) -> str:
    """Nodo que sigue al revisor en el flujo, o el final."""
    return next_after(flow, pipeline_templates.review_loop().reviewer)


def route_after_revisor(state: AgentState) -> str:
    """Arista condicional tras el revisor, construida desde el bucle del proyecto."""
    return make_review_router(pipeline_templates.review_loop(slug_from_state(state)))(state)


async def _load_project_agents(
    project_id: Optional[uuid.UUID], flow: List[str],
) -> Dict[str, Dict[str, Any]]:
    """Perfiles de los agentes del flujo creados desde la interfaz en **este** proyecto (#786).

    Los agentes registrados por una plantilla quedan fuera: tienen su propio runner.
    En un proyecto generado, los agentes de su plantilla usan el perfil de la plantilla.
    """
    names = [
        name for name in flow
        if get_agent(name) is None and not project_profiles.declared_by_project(name)
    ]
    if project_id is None or not names:
        return {}
    async with AsyncSessionLocal() as session:
        rows = (await session.execute(
            select(AgentProfileModel).where(
                AgentProfileModel.project_id == project_id,
                AgentProfileModel.slug.in_(names),
                AgentProfileModel.is_builtin.is_(False),
            )
        )).scalars().all()
    return {row.slug: profile_from_db(row) for row in rows}


def _loops_for_flow(
    flow: List[str],
    project_slug: Optional[str],
    project_agents: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Tuple[ReviewLoop, ...]:
    """Bucles de la plantilla más uno por cada revisor genérico del flujo (#784, #794).

    El revisor puede venir de un `.agent.md` o de la base de datos (`project_agents`).
    Devuelve el trabajo al redactor del catálogo que tenga delante —o, si no hay, al agente
    anterior— y, agotadas las vueltas, detiene el flujo. Si va el primero no hay a quién
    devolverlo: se detiene.
    """
    project_agents = project_agents or {}

    def profile_of(name: str) -> Dict[str, Any]:
        return project_agents.get(name) or load_agent_profile(name) or {}

    loops = list(pipeline_templates.loops(project_slug))
    declared = {loop.reviewer for loop in loops}
    for position, name in enumerate(flow):
        if name in declared or get_agent(name) is not None:
            continue
        profile = profile_of(name)
        if profile.get("role") != REVIEWER_ROLE:
            continue
        threshold, max_loops = review_settings(profile)
        writer = next(
            (a for a in reversed(flow[:position]) if profile_of(a).get("archetype") == "redactor"),
            flow[position - 1] if position else name,
        )
        loops.append(ReviewLoop(
            reviewer=name,
            on_reject=writer,
            threshold=threshold,
            max_loops=max_loops if position else 0,
            on_exhausted="stop",
        ))
    return tuple(loops)


def _generic_result(
    final_state: Dict[str, Any],
    flow: List[str],
    project_agents: Optional[Dict[str, Dict[str, Any]]] = None,
) -> str:
    """Texto que el flujo deja como resultado cuando lo produce un agente genérico (#788).

    Manda el último agente del flujo sin contar a los revisores. Si es de una plantilla
    devuelve "": esos agentes guardan lo suyo (el Publicador).
    """
    loops = _loops_for_flow(flow, slug_from_state(final_state), project_agents)
    reviewers = {loop.reviewer for loop in loops}
    producer = next((name for name in reversed(flow) if name not in reviewers), None)
    if producer is None or get_agent(producer) is not None:
        return ""
    text, _discarded = strip_llm_metadata(final_state.get("agent_output") or "")
    return text.strip()


def _write_body(article: ArticleModel, text: str) -> None:
    article.body = text
    article.paper_html = ""  # la maquetación anterior era de otro texto; se regenera al verla


async def _save_generic_result(
    article_id: uuid.UUID,
    final_state: Dict[str, Any],
    flow: List[str],
    project_agents: Optional[Dict[str, Dict[str, Any]]] = None,
) -> None:
    """Guarda en el artículo el resultado de un flujo que termina en un agente genérico (#788).

    Solo sobre un borrador: escribir en un artículo en revisión o publicado cambiaría un
    texto sin pasar por la compuerta ni por una persona.
    """
    text = _generic_result(final_state, flow, project_agents)
    if not text:
        return
    async with AsyncSessionLocal() as session:
        article = (await session.execute(
            select(ArticleModel).where(ArticleModel.id == article_id)
        )).scalars().first()
        if article is None:
            return
        if article.status != ArticleStatus.DRAFT:
            publish_event(article_id, {
                "type": "log", "agent": "pipeline", "level": "warn",
                "message": "El resultado no se guardó: el artículo ya no está en borrador. "
                           "Se puede ver en la traza de la ejecución.",
            })
            return
        _write_body(article, text)
        session.add(article)
        await session.commit()
    publish_event(article_id, {
        "type": "log", "agent": "pipeline", "level": "info",
        "message": "Resultado guardado en el artículo.",
    })


async def _halt_for_human_review(
    article_id: uuid.UUID,
    final_state: Dict[str, Any],
    flow: List[str],
    project_agents: Optional[Dict[str, Dict[str, Any]]] = None,
) -> bool:
    """Si la ejecución terminó por agotar las vueltas sin aprobar, deja el artículo
    en `requires_human_review` (SPEC-032/AC7). Devuelve si lo hizo.

    El enrutador ya cortó el flujo (`on_exhausted: stop`): ni el Formateador ni el
    Publicador corrieron. Aquí solo se guarda lo que la persona necesita para
    decidir —el último borrador y los comentarios del revisor— y se avisa por SSE.
    Solo una persona sale de este estado: reejecutar (vuelve a `draft`) o rechazar.
    """
    # Con `on_exhausted: stop` el enrutador corta el flujo justo al agotarse las
    # vueltas, así que este predicado y el suyo coinciden por construcción.
    if not any(
        loop.on_exhausted == "stop" and loop.reviewer in flow and review_exhausted(loop, final_state)
        for loop in _loops_for_flow(flow, slug_from_state(final_state), project_agents)
    ):
        return False

    feedback = final_state.get("feedback") or []
    # El feedback se acumula entre vueltas (`operator.add`); un comentario que se
    # repite en cada pasada se muestra una sola vez.
    comentarios = list(dict.fromkeys(
        str(f) for f in (feedback if isinstance(feedback, list) else [feedback])
    ))
    async with AsyncSessionLocal() as session:
        article = (await session.execute(
            select(ArticleModel).where(ArticleModel.id == article_id)
        )).scalars().first()
        if article is None:
            return False
        article.status = ArticleStatus.REQUIRES_HUMAN_REVIEW
        propio = _generic_result(final_state, flow, project_agents)
        if propio:
            _write_body(article, propio)
        elif final_state.get("draft_text"):
            article.body = final_state["draft_text"]
        article.rejection_comment = "\n".join(comentarios) or None
        session.add(article)
        await session.commit()
    publish_event(article_id, {
        "type": "requires_human_review",
        "score": final_state.get("approval_score"),
        "review_status": final_state.get("review_status"),
        "loops": final_state.get("loop_count"),
        "feedback": comentarios,
    })
    logger.info("Article %s requires human review after %s loops", article_id, final_state.get("loop_count"))
    return True


def _in_project_scope(run):
    """Ejecuta `run` viendo solo los agentes y perfiles de su proyecto (SPEC-045/AC15).

    Con un proyecto empaquetado no cambia nada. Con uno generado sin plantilla utilizable,
    falla aquí, antes de ejecutar nada.
    """
    signature = inspect.signature(run)

    @functools.wraps(run)
    async def wrapper(*args, **kwargs):
        project = signature.bind(*args, **kwargs).arguments.get("project")
        slug = await slug_for_project_id(project.project_id if project else None)
        with generated.scope(slug):
            return await run(*args, **kwargs)

    return wrapper


class Orchestrator:
    """Dynamically compiles and executes a LangGraph flow for article generation."""

    @staticmethod
    def _load_dynamic_agent(name: str):
        """Runner de un agente definido por un perfil `.agent.md`, si existe."""
        if load_agent_profile(name) is None:
            return None
        logger.info("Registrando agente dinámico '%s' desde su perfil .agent.md", name)
        return lambda state, _name=name: run_generic_agent(_name, state)

    @staticmethod
    def compile_graph(
        flow_sequence: List[str],
        project_slug: Optional[str] = None,
        project_agents: Optional[Dict[str, Dict[str, Any]]] = None,
    ) -> Any:
        """Compila el grafo del flujo pedido (SPEC-013 / T8.3).

        El motor ya no conoce a los agentes ni al bucle de Publicaciones: la forma
        del pipeline sale de `GraphSpec` y los nodos del registro de agentes. Lo
        que antes eran tres condiciones con el nombre `"revisor"` escrito dentro
        del orquestador es ahora la declaración del proyecto.
        """
        if not flow_sequence:
            raise ValueError("flow_sequence cannot be empty")

        with generated.scope(project_slug):
            return Orchestrator._compile(flow_sequence, project_slug, project_agents)

    @staticmethod
    def _compile(
        flow_sequence: List[str],
        project_slug: Optional[str],
        project_agents: Optional[Dict[str, Dict[str, Any]]],
    ) -> Any:
        pipeline_templates.register_project(project_slug)
        project_agents = project_agents or {}
        # La secuencia la pide quien lanza el pipeline (puede ser un subconjunto:
        # reejecutar solo revisor+formateador); los bucles los pone la plantilla.
        spec = GraphSpec(
            sequence=tuple(flow_sequence),
            loops=_loops_for_flow(flow_sequence, project_slug, project_agents),
        )

        def node_factory(name: str):
            profile = project_agents.get(name)
            if profile is not None and get_agent(name) is None:
                # El perfil de la base manda sobre un `.agent.md` del mismo nombre.
                def runner(state, _name=name, _profile=profile):
                    return run_generic_agent(_name, state, _profile)
            else:
                runner = resolve_runner(name, Orchestrator._load_dynamic_agent)
            return make_node_wrapper(name, runner)

        return build_graph(
            spec,
            node_factory=node_factory,
            state_type=AgentState,
            checkpointer=_pipeline_checkpointer,
        )

    @classmethod
    @_in_project_scope
    async def run(
        cls,
        article_id: uuid.UUID,
        author_id: uuid.UUID,
        title: str,
        keywords: List[str],
        scientific_format: str,
        flow_sequence: List[str],
        project: Optional[ProjectContext] = None,
        agent_settings: Dict[str, Any] = None,
        context_description: str = "",
        initial_draft_text: str = "",
        article_outline: str = "",
        resume: bool = False,
        plan_id: Optional[uuid.UUID] = None,
        launch_notes: Optional[List[str]] = None,
        paper_type: Optional[str] = None,
        components: Optional[List[Dict[str, str]]] = None,
        author_proposal: str = "",
        author_tables: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """Execute the compiled LangGraph flow and return the final state.

        When ``resume`` is True, re-invoke the graph from the last persisted
        checkpoint (the node that previously failed) instead of starting over, so
        the work already done by completed agents is preserved.
        """
        # Plantilla del proyecto del artículo (T27.6c): bucle, compuerta, abstención...
        project_slug = await slug_for_project_id(project.project_id if project else None)
        pipeline_templates.register_project(project_slug)
        project_agents = await _load_project_agents(
            project.project_id if project else None, flow_sequence,
        )
        compiled_graph = cls.compile_graph(flow_sequence, project_slug, project_agents)
        config = _thread_config(article_id)

        # Resume only makes sense if a checkpoint actually exists; otherwise fall
        # back to a clean run so we never hang waiting for non-existent state.
        if resume and not await has_pipeline_checkpoint(article_id):
            logger.warning(
                "Resume requested for article %s but no checkpoint found — starting fresh.",
                article_id,
            )
            resume = False

        if not resume:
            # Clear any stale checkpoint from a previous attempt so a fresh run
            # starts from START instead of resuming an old thread.
            try:
                await _pipeline_checkpointer.adelete_thread(str(article_id))
            except Exception:
                pass

        initial_state = AgentState(
            article_id=article_id,
            author_id=author_id,
            project_id=project.project_id if project else None,
            project_slug=project_slug,
            title=title,
            keywords=keywords,
            research_data="",
            agent_output="",
            sources=[],
            draft_text=initial_draft_text,
            feedback=[],
            approval_score=100.0,
            formatted_text="",
            scientific_format=scientific_format,
            published_url="",
            metadata={},
            flow_sequence=flow_sequence,
            current_step_index=0,
            loop_count=0,
            agent_settings=agent_settings or {},
            context_description=context_description,
            article_outline=article_outline,
            paper_type=paper_type,
            components=components or [],
            author_proposal=author_proposal or "",
            author_tables=list(author_tables or []),
            plan_id=str(plan_id) if plan_id else None,
            unattended=plan_id is not None,
        )

        verb = "Resuming" if resume else "Starting"
        logger.info(f"{verb} LangGraph run for article {article_id} with sequence {flow_sequence}")

        # Registrar la corrutina como cancelable. La tarea es local a este worker;
        # lo que se comparte por el bus es la marca de «en curso» y el handler que
        # atiende una cancelación pedida desde otro worker (SPEC-018/T4.3).
        bus = get_bus()
        current_task = asyncio.current_task()
        if current_task is not None:
            active_tasks[article_id] = current_task
            bus.register_cancel_handler(article_id, current_task.cancel)
        await bus.mark_running(article_id)

        # Span raíz de la ejecución (SPEC-019/T5.3/AC3): los de cada agente cuelgan
        # de este, así que la traza enseña dónde se fue el tiempo dentro del
        # pipeline. Se abre a mano —y no con `with`— porque el cuerpo de la
        # ejecución vive en el try/finally que sigue.
        _span_pipeline_ctx = span(
            "pipeline.run",
            **{
                "article.id": str(article_id),
                "pipeline.agents": " → ".join(flow_sequence),
                "pipeline.resumed": resume,
            },
        )
        _span_pipeline = _span_pipeline_ctx.__enter__()

        # Open log buffer for this run
        _log_buffers[article_id] = []
        ts_start = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        header_title = "PIPELINE LOG (REANUDADO)" if resume else "PIPELINE LOG"
        _log_buffers[article_id].append(
            f"{'='*60}\n"
            f"{header_title} — {title}\n"
            f"Artículo ID : {article_id}\n"
            f"Inicio      : {ts_start}\n"
            f"Agentes     : {' → '.join(flow_sequence)}\n"
            f"{'='*60}"
        )
        for nota in (launch_notes or []):
            _log_buffers[article_id].append(f"[AVISO] {nota}")
            publish_event(article_id, {
                "type": "log", "agent": "pipeline", "message": nota, "level": "warn"})
        if plan_id:
            _log_buffers[article_id].append(
                f"Ejecución por plan {plan_id}: ininterrumpida, sin pausas humanas")
        if resume:
            publish_event(article_id, {
                "type": "log", "agent": "pipeline",
                "message": "↻ Reanudando pipeline desde el último checkpoint", "level": "info",
            })

        try:
            # On resume, pass None so LangGraph continues from the checkpoint
            # (re-running the node that failed) rather than re-seeding from START.
            # A transient failure (e.g. Ollama briefly unreachable) that survives the
            # LLM-layer retries is auto-resumed from the last checkpoint a few times
            # before we surface the error for a manual retry.
            from app.core.config import settings
            max_auto = int(getattr(settings, "PIPELINE_AUTO_RESUME_ATTEMPTS", 2) or 0)
            auto_delay = float(getattr(settings, "PIPELINE_AUTO_RESUME_DELAY", 3.0) or 0.0)

            local_resume = resume
            auto_attempt = 0
            while True:
                try:
                    graph_input = None if local_resume else initial_state
                    final_state = await compiled_graph.ainvoke(graph_input, config=config)
                    break
                except asyncio.CancelledError:
                    raise
                except TransientLLMError as exc:
                    can_auto = (
                        auto_attempt < max_auto
                        and await has_pipeline_checkpoint(article_id)
                    )
                    if not can_auto:
                        raise
                    auto_attempt += 1
                    publish_event(article_id, {
                        "type": "log", "agent": "pipeline", "level": "warn",
                        "message": (
                            f"↻ Error transitorio; reanudando automáticamente desde el "
                            f"checkpoint (intento {auto_attempt}/{max_auto}) en {auto_delay:.0f}s…"
                        ),
                    })
                    logger.warning(
                        "Auto-resuming article %s after transient error (attempt %d/%d): %s",
                        article_id, auto_attempt, max_auto, exc,
                    )
                    await asyncio.sleep(auto_delay)
                    local_resume = True  # subsequent attempts continue from checkpoint
            ts_end = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            _log_buffers.setdefault(article_id, []).append(
                f"\n{'='*60}\nFIN — {ts_end} — Pipeline completado con éxito\n{'='*60}"
            )
            halted = await _halt_for_human_review(
                article_id, final_state, flow_sequence, project_agents)
            # Antes del `done`: al recibirlo, la pantalla vuelve a leer el artículo.
            if not halted and not final_state.get("abstained"):
                await _save_generic_result(article_id, final_state, flow_sequence, project_agents)
            if final_state.get("abstained"):
                # SPEC-034/AC13: el motor detuvo el flujo por abstención. No es «completado»:
                # el cierre lo dice (`outcome`) y lleva k/N para que la pantalla no tenga que
                # reconstruirlo. El artículo no se toca: sigue en borrador.
                _log_buffers[article_id][-1] = (
                    f"\n{'='*60}\nFIN — {ts_end} — Pipeline detenido por abstención del Investigador\n{'='*60}"
                )
                abstencion = final_state.get("abstention") or {}
                publish_event(article_id, {
                    "type": "done",
                    "outcome": "abstained",
                    "message": abstencion.get("message"),
                    "verified_sources": abstencion.get("verified_sources"),
                    "min_sources": abstencion.get("min_sources"),
                    "reason": abstencion.get("reason"),
                })
                logger.info("Run for article %s stopped by abstention", article_id)
            else:
                publish_event(article_id, {"type": "done"})
                logger.info(f"Completed LangGraph run for article {article_id}")
            _flush_log_file(article_id, title)
            # Run finished cleanly — drop the checkpoint to free memory.
            try:
                await _pipeline_checkpointer.adelete_thread(str(article_id))
            except Exception:
                pass
            return final_state
        except asyncio.CancelledError:
            ts_end = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            _log_buffers.setdefault(article_id, []).append(
                f"\n{'='*60}\nCANCELADO — {ts_end} — Pipeline detenido por el usuario\n{'='*60}"
            )
            publish_event(article_id, {"type": "cancelled"})
            logger.info(f"Pipeline cancelled for article {article_id}")
            _flush_log_file(article_id, title)
            # Leave article in DRAFT — no further DB writes needed
            raise
        except Exception as exc:
            ts_end = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            _log_buffers.setdefault(article_id, []).append(
                f"\n{'='*60}\nERROR — {ts_end} — {exc}\n{'='*60}"
            )
            # A checkpoint of the last successful node remains, so the run can be
            # resumed from where it broke. Tell the client it may offer "resume".
            can_resume = await has_pipeline_checkpoint(article_id)
            publish_event(article_id, {
                "type": "done_error", "error": str(exc), "can_resume": can_resume,
            })
            logger.error(f"LangGraph run failed for article {article_id}: {exc}")
            record_error(_span_pipeline, exc)
            _flush_log_file(article_id, title)
            raise
        finally:
            active_tasks.pop(article_id, None)
            bus.unregister_cancel_handler(article_id)
            await bus.clear_running(article_id)
            _span_pipeline_ctx.__exit__(None, None, None)
