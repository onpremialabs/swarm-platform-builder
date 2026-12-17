import { agentMeta } from './catalog';
import { tr } from './i18n/useT';

// Compuerta de publicación (SPEC-032, ADR-0011): textos y ayudas para mostrarla.
//
// El backend responde con códigos estables (`detail.code`); aquí se traducen a algo
// que una persona pueda actuar. Si el backend añade un código y aquí no se traduce,
// un test estructural lo detecta (`test_frontend_gate.py`). Los textos viven en el
// catálogo y se resuelven al leerlos, así que siguen el idioma elegido.

/** `{ código: clave }` → `{ código: texto en el idioma actual }`. */
function translated(keys) {
  return Object.defineProperties({}, Object.fromEntries(
    Object.entries(keys).map(([code, key]) => [code, { get: () => tr(key), enumerable: true }]),
  ));
}

export const CRITERION_LABELS = translated({
  reference_existence: 'gate.criteria.reference_existence',
  reference_structure: 'gate.criteria.reference_structure',
  retractions: 'gate.criteria.retractions',
  placeholders: 'gate.criteria.placeholders',
  imrad_structure: 'gate.criteria.imrad_structure',
  unsourced_figures: 'gate.criteria.unsourced_figures',
  citation_support: 'gate.criteria.citation_support',
});

const status = (key, cls) => ({ cls, get label() { return tr(key); } });

export const CRITERION_STATUS = {
  passed: status('gate.status.passed', 'badge-approved'),
  failed: status('gate.status.failed', 'badge-error'),
  not_verified: status('gate.status.not_verified', 'badge-pending'),
  not_implemented: status('gate.status.not_implemented', 'badge-draft'),
};

// Un criterio `failed` o `not_verified` bloquea; `not_implemented` no (AC5).
export const BLOCKING = new Set(['failed', 'not_verified']);

/** Nombre de un agente: sale del catálogo del proyecto, que es la única lista (T8.6). */
export function agentLabel(agentId) {
  return agentMeta(agentId).label || agentId;
}

// Códigos de 409/403 de `approve`, `publish` y `responsible-author`.
export const GATE_ERROR_MESSAGES = translated({
  no_responsible_author: 'gate.errors.no_responsible_author',
  no_gate_report: 'gate.errors.no_gate_report',
  text_changed: 'gate.errors.text_changed',
  gate_blockers: 'gate.errors.gate_blockers',
  not_reviewer: 'gate.errors.not_reviewer',
  owner_cannot_approve: 'gate.errors.owner_cannot_approve',
  review_missing: 'gate.errors.review_missing',
  review_not_verified: 'gate.errors.review_not_verified',
  score_below_threshold: 'gate.errors.score_below_threshold',
  not_coherent: 'gate.errors.not_coherent',
  no_approval: 'gate.errors.no_approval',
  approval_stale: 'gate.errors.approval_stale',
});

/**
 * Texto de un error de la API de artículos: acepta `detail` como cadena o como
 * `{code, message}` y prefiere la explicación accionable de este módulo.
 */
export function describeApiError(err, fallback = tr('gate.actionFailed')) {
  const detail = err?.response?.data?.detail;
  if (!detail) return fallback;
  if (typeof detail === 'string') return detail;
  return GATE_ERROR_MESSAGES[detail.code] || detail.message || fallback;
}

// Por qué una cita no se da por respaldada (códigos de `citation_support.py`).
export const CITATION_REASONS = translated({
  unmapped: 'gate.citationReasons.unmapped',
  no_fragment: 'gate.citationReasons.no_fragment',
  no_claim: 'gate.citationReasons.no_claim',
  cross_language: 'gate.citationReasons.cross_language',
  low_overlap: 'gate.citationReasons.low_overlap',
  judge_unsupported: 'gate.citationReasons.judge_unsupported',
  judge_partial: 'gate.citationReasons.judge_partial',
  judge_unavailable: 'gate.citationReasons.judge_unavailable',
  map_unavailable: 'gate.citationReasons.map_unavailable',
  no_citations: 'gate.citationReasons.no_citations',
});

/** Resumen de una línea de la evidencia de un criterio. */
export function evidenceLines(criterion) {
  const out = [];
  for (const e of criterion?.evidence || []) {
    const citation = criterion.criterion === 'citation_support' && CITATION_REASONS[e.reason || e.problem];
    if (citation) {
      out.push(e.citation_key ? tr('gate.evidence.citation', { key: e.citation_key, reason: citation }) : citation);
    } else if (e.reason) out.push(e.title ? tr('gate.evidence.reason', { title: e.title, reason: e.reason }) : e.reason);
    else if (e.missing) out.push(tr('gate.evidence.missing', { title: e.title, fields: e.missing.join(', ') }));
    else if (e.pattern) out.push(tr('gate.evidence.pattern', { pattern: e.pattern, line: e.line, column: e.column }));
    else if (e.figure) out.push(tr('gate.evidence.figure', { figure: e.figure, line: e.line, sentence: e.sentence }));
    else if (e.problem === 'origins_unavailable') out.push(tr('gate.evidence.originsUnavailable'));
    else if (e.problem) out.push(`${e.section}: ${e.problem}`);
  }
  return out;
}

// Fases del plan del framework (SPEC-032) y qué dato falta para cada criterio que aún
// no se comprueba: se muestra para que «sin comprobar» no parezca «superado».
export const PENDING_REASONS = translated({
  V01: 'gate.pendingReasons.V01',
  V05: 'gate.pendingReasons.V05',
  V06: 'gate.pendingReasons.V06',
  V07: 'gate.pendingReasons.V07',
  V08: 'gate.pendingReasons.V08',
  V12: 'gate.pendingReasons.V12',
  V13: 'gate.pendingReasons.V13',
  V14: 'gate.pendingReasons.V14',
  V16: 'gate.pendingReasons.V16',
});

export const ACTION_LABELS = {
  rerun_agent: (agent) => tr('gate.actions.rerun', { agent: agentLabel(agent) }),
  provide_doi: () => tr('gate.actions.provideDoi'),
  edit_text: () => tr('gate.actions.editText'),
};

/** Líneas de lo que se comprobó en un criterio (`summary` del informe; ausente en informes antiguos). */
export function summaryLines(criterion) {
  const s = criterion?.summary;
  if (!s) return [];
  switch (s.code) {
    case 'reference_existence':
      return [
        tr('gate.summary.resolved', { ok: s.ok, total: s.total }),
        ...(s.author_supplied || []).map((a) => tr(
          a.severity === 'warn' ? 'gate.summary.suppliedWarn' : 'gate.summary.suppliedBlock', { title: a.title })),
        ...(s.retraction_unchecked ? [tr('gate.summary.retractionUnchecked', { n: s.retraction_unchecked })] : []),
      ];
    case 'reference_structure':
      return [tr('gate.summary.complete', { ok: s.ok, total: s.total })];
    case 'retractions': {
      const out = [];
      if (s.retracted) out.push(tr('gate.summary.retracted', { n: s.retracted }));
      if (s.concern) out.push(tr('gate.summary.concern', { n: s.concern }));
      if (s.unchecked) out.push(tr('gate.summary.unchecked', { n: s.unchecked }));
      return out.length ? out : [tr('gate.summary.noRetractions')];
    }
    case 'placeholders':
      return s.found ? [tr('gate.summary.placeholdersFound', { n: s.found })] : [tr('gate.summary.noPlaceholders')];
    case 'imrad_structure':
      // SPEC-046: con un tipo de paper, el informe lo nombra y lista lo que quedó sin evidencia.
      return [
        ...(s.paper_type ? [tr('gate.summary.paperType', { type: s.paper_type.name })] : []),
        ...(s.problems?.length
          ? []
          : [tr('gate.summary.sections', { sections: (s.sections || []).join(', ') })]),
        ...(s.uncovered?.length
          ? [tr('gate.summary.uncovered', { sections: s.uncovered.join(', ') })]
          : []),
      ];
    case 'unsourced_figures':
      return s.found
        ? [tr('gate.summary.figuresFound', { n: s.found })]
        : [tr('gate.summary.noFiguresFound')];
    default:
      return [];
  }
}

/** Qué hacer a continuación según el informe; `null` si no hay nada que proponer. */
export function nextStep(data) {
  const report = data?.report;
  if (!report) return { code: 'evaluate', text: tr('gate.next.evaluate'), action: { action: 'reevaluate' } };
  if (!data.current) {
    return { code: 'stale', text: tr('gate.next.stale'), action: { action: 'reevaluate' } };
  }
  const blocking = (report.criteria?.criteria || []).filter((c) => BLOCKING.has(c.status));
  if (blocking.length === 0) {
    return { code: 'approve', text: tr('gate.next.approve'), action: null };
  }
  const first = blocking.find((c) => c.actions?.length) || blocking[0];
  return {
    code: 'fix',
    text: tr('gate.next.fix', { criterion: CRITERION_LABELS[first.criterion] || first.criterion }),
    action: first.actions?.[0] ? { ...first.actions[0], criterion: first.criterion } : null,
  };
}

/**
 * Etapas del manuscrito hasta «Publicado» y en qué punto está cada una (FW §3).
 * Los agentes salen de `agentIds` (el catálogo del proyecto); la compuerta, la
 * aprobación y la publicación se derivan del artículo y del informe. Estados:
 * `done`, `current`, `failed` o `pending`.
 */
export function stageStates({ article, runs, gateData, agentIds }) {
  const latest = {};
  for (const r of [...(runs || [])].sort((a, b) => String(a.started_at).localeCompare(String(b.started_at)))) {
    latest[r.agent_name] = r;
  }
  const stages = agentIds.map((id) => {
    const run = latest[id];
    const state = !run ? 'pending'
      : run.status === 'completed' ? 'done'
      : run.status === 'failed' ? 'failed'
      : 'current';
    return { id, label: agentLabel(id), state };
  });
  const review = gateData?.report?.criteria?.review;
  if (review && typeof review.approval_score === 'number') {
    const rev = stages.find((s) => s.id === 'revisor');
    if (rev) rev.detail = `${review.approval_score}/100`;
  }

  const report = gateData?.report;
  const gateState = !report ? 'pending'
    : !gateData.current ? 'current'
    : report.criteria?.passed ? 'done' : 'failed';
  const published = article?.status === 'published';
  const approved = published || article?.status === 'approved';
  stages.push({ id: 'gate', labelKey: 'stages.gate', state: gateState });
  stages.push({
    id: 'approval', labelKey: 'stages.approval',
    state: approved ? 'done' : gateState === 'done' ? 'current' : 'pending',
  });
  stages.push({ id: 'published', labelKey: 'stages.published', state: published ? 'done' : 'pending' });
  return stages;
}

/**
 * AC18 (SPEC-032): ¿se debe avisar de que la aprobación no fue independiente? Solo con
 * `self_approved === true` y con informe: el backend lo manda únicamente si hay una
 * aprobación dada por quien lanzó el pipeline. El texto sale del catálogo (es/en), no
 * del `notice` del backend, que viene en un solo idioma.
 */
export function isSelfApproved(data) {
  return Boolean(data?.report) && data.self_approved === true;
}
