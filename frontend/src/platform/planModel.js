// Lógica pura de la pantalla «Plan de redacción» (SPEC-043 / T31.7).
//
// Vive aparte del componente para poder probarla con `node --test` (no hay
// tests de componente en el repo). No conoce a ningún agente: lo que el
// proyecto declara llega por parámetro.

/** Nombres de los agentes del plan, en orden. */
export function planAgentNames(plan) {
  return (plan?.plan?.agents || []).map((a) => a.agent);
}

/** Copia editable: `[{agent, reason, model?}]`. */
export function draftFromPlan(plan) {
  return (plan?.plan?.agents || []).map((a) => ({ ...a }));
}

/** Quita el agente de la posición `i`. */
export function removeAt(draft, i) {
  return draft.filter((_, k) => k !== i);
}

/** Mueve el agente de `i` a `i + delta`; fuera de rango no hace nada. */
export function moveBy(draft, i, delta) {
  const j = i + delta;
  if (i < 0 || i >= draft.length || j < 0 || j >= draft.length) return draft;
  const out = draft.slice();
  [out[i], out[j]] = [out[j], out[i]];
  return out;
}

/** Añade un agente del catálogo al final (un agente no se repite en el plan). */
export function addAgent(draft, agent) {
  if (!agent || draft.some((a) => a.agent === agent)) return draft;
  return [...draft, { agent }];
}

/** Fija (o quita, con vacío) el modelo del agente de la posición `i`. */
export function setModelAt(draft, i, model) {
  return draft.map((a, k) => {
    if (k !== i) return a;
    const { model: _previo, ...resto } = a;
    return model ? { ...resto, model } : resto;
  });
}

/** Agentes del catálogo que aún no están en el borrador. */
export function addableAgents(catalogIds, draft) {
  const usados = new Set(draft.map((a) => a.agent));
  return (catalogIds || []).filter((id) => !usados.has(id));
}

/** ¿El borrador difiere del plan guardado (orden, agentes o modelos)? */
export function isDirty(plan, draft) {
  const base = plan?.plan?.agents || [];
  if (base.length !== draft.length) return true;
  return base.some((a, i) => a.agent !== draft[i].agent || (a.model || '') !== (draft[i].model || ''));
}

/** Cuerpo del PUT: `agent`, el motivo existente y `model` si lo hay. */
export function editPayload(draft) {
  return {
    agents: draft.map((a) => {
      const out = { agent: a.agent };
      if (a.reason) out.reason = a.reason;
      if (a.model) out.model = a.model;
      return out;
    }),
  };
}

/** Reglas fallidas de la validación guardada. */
export function failedRules(plan) {
  return (plan?.validation?.rules || []).filter((r) => r.passed === false);
}

/** Avisos (no bloqueantes) de la validación del plan. */
export function warningIssues(plan) {
  return (plan?.validation?.plan?.issues || []).filter((i) => i.severity !== 'error');
}

/** Recomendación de modelo para un agente; `null` si el plan no la trae. */
export function recommendationFor(plan, agent) {
  return (plan?.plan?.model_recommendations || []).find((r) => r.agent === agent) || null;
}

/** Lo que falta del RAG, con la acción que lo resuelve (T31.3). */
export function ragSummary(plan) {
  const rag = plan?.validation?.rag;
  if (!rag) return { state: 'unknown' };
  if (!rag.applicable) return { state: 'notApplicable' };
  if (rag.unavailable) return { state: 'unavailable', messages: rag.messages || [], actions: rag.actions || [] };
  return {
    state: rag.ready ? 'ready' : 'missing',
    verified: rag.verified_sources,
    minSources: rag.min_sources,
    fragments: rag.substantive_fragments,
    minFragments: rag.min_substantive_fragments,
    missingSources: rag.missing_sources || 0,
    missingFragments: rag.missing_fragments || 0,
    messages: rag.messages || [],
    actions: rag.actions || [],
  };
}

const TIENE_ZONA = /(Z|[+-]\d\d:?\d\d)$/i;

/** Fecha ISO del backend (UTC sin zona) como ISO con zona, para que `Date` no la lea como local. */
export function asUtc(iso) {
  if (!iso) return iso;
  return TIENE_ZONA.test(iso) ? iso : `${iso}Z`;
}

/** Estado de la conversación de contexto a partir de la respuesta del turno. */
export function conversationView(turn, now = Date.now()) {
  if (!turn) return { started: false, canSend: true };
  // El backend serializa fechas UTC sin zona: se interpretan como UTC.
  const expiresMs = turn.expires_at ? Date.parse(asUtc(turn.expires_at)) : null;
  const expired = turn.status === 'open' && expiresMs != null && expiresMs <= now;
  return {
    started: true,
    status: turn.status,
    expired,
    minutesLeft: expiresMs == null ? null : Math.max(0, Math.ceil((expiresMs - now) / 60000)),
    turnsLeft: Math.max(0, (turn.max_turns || 0) - (turn.turns_used || 0)),
    canSend: turn.status === 'open' && !expired,
  };
}

/**
 * Un error de la API como `{kind, status, reasons, message}`.
 * 403: no es autor/admin. 409 con `reasons`: la revalidación al lanzar falló.
 */
export function describeApiError(err) {
  const status = err?.response?.status ?? null;
  const detail = err?.response?.data?.detail;
  const objeto = detail && typeof detail === 'object' && !Array.isArray(detail);
  const reasons = objeto && Array.isArray(detail.reasons) ? detail.reasons : [];
  let message = null;
  if (typeof detail === 'string') message = detail;
  else if (objeto && typeof detail.message === 'string') message = detail.message;
  else if (objeto && typeof detail.error === 'string') message = detail.error;
  let kind = 'other';
  if (!err?.response) kind = 'offline';
  else if (status === 403) kind = 'forbidden';
  else if (status === 409 && reasons.length) kind = 'revalidation';
  else if (status === 409) kind = 'conflict';
  else if (status === 422) kind = 'invalid';
  else if (status === 503) kind = 'unavailable';
  return { kind, status, reasons, message };
}

/**
 * Traza unificada por composición (sin escribir en `agent_run_steps`, bitácora 680):
 * los pasos del plan (`/plan/explain`) y los de la ejecución que produjo el texto
 * (`/explain`), en orden cronológico. Cada elemento lleva `source: 'plan' | 'run'`.
 */
export function composeTrace(planTrace, runTrace) {
  const plan = (planTrace?.steps || []).map((s) => ({ ...s, source: 'plan', when: s.at }));
  const run = (runTrace?.available ? runTrace.steps || [] : []).map((s) => ({
    ...s, source: 'run', when: s.created_at,
  }));
  return [...plan, ...run].sort((a, b) => String(a.when).localeCompare(String(b.when)));
}
