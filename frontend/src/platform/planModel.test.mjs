import test from 'node:test';
import assert from 'node:assert/strict';
import {
  addAgent, addableAgents, asUtc, composeTrace, conversationView, describeApiError, draftFromPlan,
  editPayload, failedRules, isDirty, moveBy, ragSummary, recommendationFor, removeAt, setModelAt,
} from './planModel.js';

const plan = (agents, extra = {}) => ({ plan: { agents }, validation: {}, ...extra });
const names = (d) => d.map((a) => a.agent);

test('mover, quitar y añadir respetan el orden y no repiten agentes', () => {
  const d = draftFromPlan(plan([{ agent: 'a' }, { agent: 'b' }, { agent: 'c' }]));
  assert.deepEqual(names(moveBy(d, 0, 1)), ['b', 'a', 'c']);
  assert.deepEqual(names(moveBy(d, 0, -1)), ['a', 'b', 'c']);
  assert.deepEqual(names(moveBy(d, 2, 1)), ['a', 'b', 'c']);
  assert.deepEqual(names(removeAt(d, 1)), ['a', 'c']);
  assert.deepEqual(names(addAgent(d, 'd')), ['a', 'b', 'c', 'd']);
  assert.deepEqual(names(addAgent(d, 'a')), ['a', 'b', 'c']);
  assert.deepEqual(addableAgents(['a', 'z'], d), ['z']);
});

test('el borrador se compara con el plan guardado: orden, agentes y modelo', () => {
  const p = plan([{ agent: 'a', model: 'm1' }, { agent: 'b' }]);
  const d = draftFromPlan(p);
  assert.equal(isDirty(p, d), false);
  assert.equal(isDirty(p, moveBy(d, 0, 1)), true);
  assert.equal(isDirty(p, removeAt(d, 1)), true);
  assert.equal(isDirty(p, setModelAt(d, 0, 'm2')), true);
  assert.equal(isDirty(p, setModelAt(d, 0, 'm1')), false);
  assert.equal(isDirty(p, setModelAt(d, 1, '')), false);
});

test('el cuerpo del PUT lleva agente, motivo y modelo solo si existen', () => {
  const d = setModelAt([{ agent: 'a', reason: 'r' }, { agent: 'b' }], 1, 'x');
  assert.deepEqual(editPayload(d), { agents: [{ agent: 'a', reason: 'r' }, { agent: 'b', model: 'x' }] });
  assert.equal('model' in editPayload(setModelAt(d, 1, '')).agents[1], false);
});

test('errores de la API: 403 autoría, 409 con motivos al lanzar, y el resto', () => {
  const e = (status, detail) => ({ response: { status, data: { detail } } });
  assert.equal(describeApiError(e(403, 'Forbidden')).kind, 'forbidden');
  const r = describeApiError(e(409, { message: 'no se puede', reasons: [{ rule: 'rag_readiness', message: 'faltan' }] }));
  assert.equal(r.kind, 'revalidation');
  assert.equal(r.reasons[0].rule, 'rag_readiness');
  assert.equal(r.message, 'no se puede');
  assert.equal(describeApiError(e(409, 'otro')).kind, 'conflict');
  assert.equal(describeApiError(e(422, { error: 'x', issues: [] })).kind, 'invalid');
  assert.equal(describeApiError(e(503, { error: 'caído' })).kind, 'unavailable');
  assert.equal(describeApiError({}).kind, 'offline');
});

test('estado de la conversación: turnos, caducidad y si se puede escribir', () => {
  const ahora = Date.parse('2026-11-30T12:00:00Z');
  const open = { status: 'open', turns_used: 3, max_turns: 8, expires_at: '2026-11-30T12:30:00' };
  const v = conversationView(open, ahora);
  assert.equal(v.turnsLeft, 5);
  assert.equal(v.minutesLeft, 30);
  assert.equal(v.canSend, true);
  assert.equal(conversationView(open, ahora + 31 * 60000).expired, true);
  assert.equal(conversationView(open, ahora + 31 * 60000).canSend, false);
  assert.equal(conversationView({ ...open, status: 'ready' }, ahora + 99 * 60000).expired, false);
  assert.equal(conversationView({ ...open, status: 'failed' }, ahora).canSend, false);
  assert.equal(conversationView(null).canSend, true);
  assert.equal(asUtc('2026-01-01T00:00:00'), '2026-01-01T00:00:00Z');
  assert.equal(asUtc('2026-01-01T00:00:00+02:00'), '2026-01-01T00:00:00+02:00');
});

test('RAG: qué falta y la acción que lo resuelve', () => {
  const rag = { applicable: true, ready: false, unavailable: false, verified_sources: 1, min_sources: 3,
    substantive_fragments: 2, min_substantive_fragments: 5, missing_sources: 2, missing_fragments: 3,
    messages: ['faltan fuentes'], actions: ['Sube documentos'] };
  const s = ragSummary({ validation: { rag } });
  assert.equal(s.state, 'missing');
  assert.equal(s.missingSources, 2);
  assert.deepEqual(s.actions, ['Sube documentos']);
  assert.equal(ragSummary({ validation: { rag: { ...rag, ready: true } } }).state, 'ready');
  assert.equal(ragSummary({ validation: { rag: { applicable: false } } }).state, 'notApplicable');
  assert.equal(ragSummary({ validation: { rag: { ...rag, unavailable: true } } }).state, 'unavailable');
  assert.equal(ragSummary({ validation: {} }).state, 'unknown');
});

test('reglas fallidas y recomendaciones de modelo', () => {
  const p = plan([{ agent: 'a' }], {
    validation: { rules: [{ rule: 'x', passed: true }, { rule: 'y', passed: false, messages: ['m'] }] },
  });
  assert.deepEqual(failedRules(p).map((r) => r.rule), ['y']);
  assert.equal(recommendationFor(p, 'a'), null);
  const q = { plan: { agents: [], model_recommendations: [{ agent: 'a', model: 'm' }] } };
  assert.equal(recommendationFor(q, 'a').model, 'm');
});

test('la traza unificada compone plan y ejecución en orden cronológico', () => {
  const planTrace = { steps: [{ step: 'proposal', at: '2026-11-30T10:00:00' }, { step: 'launch', at: '2026-11-30T10:05:00' }] };
  const runTrace = { available: true, steps: [{ agent_name: 'a', created_at: '2026-11-30T10:06:00' }] };
  const t = composeTrace(planTrace, runTrace);
  assert.deepEqual(t.map((s) => s.source), ['plan', 'plan', 'run']);
  assert.deepEqual(composeTrace(planTrace, { available: false, steps: [{}] }).map((s) => s.source), ['plan', 'plan']);
  assert.deepEqual(composeTrace(null, null), []);
});
