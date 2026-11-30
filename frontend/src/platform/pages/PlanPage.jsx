// Pantalla «Plan de redacción» — SPEC-043 / T31.7 (AC1, AC6, AC9).
//
// Cuatro bloques en el orden en que se usan: 1) el agente conversacional recoge el
// contexto (enfoque, palabras clave, formato) turno a turno; 2) el planificador
// propone la secuencia de agentes, que la persona edita; 3) el estado del RAG dice
// qué falta y qué lo resuelve; 4) se aprueba y se lanza con `plan_id`, sin pausas.
//
// Vive en `platform/`: no sabe qué agentes ni qué rutas tiene el proyecto. Los
// agentes salen de `agentCatalog` y las rutas de `planRoutes`, que el proyecto
// registra en `main.jsx`.
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom';
import toast from 'react-hot-toast';
import {
  AlertTriangle, ArrowDown, ArrowLeft, ArrowUp, CheckCircle, ChevronDown, ChevronRight,
  ListChecks, Play, Plus, RotateCw, Save, Send, Sparkles, Trash2,
} from 'lucide-react';
import { agentIds, agentLabel, agentMeta } from '../agentCatalog';
import { planRoutes } from '../planRoutes';
import { agentsApi } from '../api/agents';
import { plansApi } from '../api/plans';
import { AsyncState, EmptyState } from '../components/ui/states';
import { useTranslation } from '../i18n';
import {
  addAgent, addableAgents, asUtc, conversationView, describeApiError, draftFromPlan, editPayload,
  failedRules, isDirty, moveBy, planAgentNames, ragSummary, recommendationFor, removeAt,
  setModelAt, warningIssues,
} from '../planModel';

const card = { display: 'flex', flexDirection: 'column', gap: 'var(--space-3)' };
const muted = { fontSize: 'var(--font-size-xs)', color: 'var(--text-muted)' };

/** Mensaje de un error de la API, con los motivos por regla si los hay. */
function ErrorBox({ error }) {
  const { t } = useTranslation();
  if (!error) return null;
  const clave = {
    forbidden: t('plan.error.forbidden'),
    revalidation: t('plan.error.revalidation'),
    conflict: t('plan.error.conflict'),
    invalid: t('plan.error.invalid'),
    unavailable: t('plan.error.unavailable'),
    offline: t('plan.error.offline'),
    other: t('plan.error.other'),
  }[error.kind];
  return (
    <div role="alert" style={{
      padding: 'var(--space-3)', borderRadius: 'var(--radius-md)',
      background: 'var(--error-bg)', color: 'var(--error)', fontSize: 'var(--font-size-sm)',
    }}>
      <strong>{clave}</strong>
      {error.message && <div>{error.message}</div>}
      {error.reasons.length > 0 && (
        <ul style={{ margin: 'var(--space-2) 0 0', paddingLeft: 'var(--space-5)' }}>
          {error.reasons.map((r, i) => (
            <li key={`${r.rule}-${i}`}>
              <code>{r.rule}</code>: {r.message}
              {(r.actions || []).map((a) => <div key={a} style={muted}>{a}</div>)}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function ContextChat({ articleId, onReady, onError }) {
  const { t, formatDate } = useTranslation();
  const [messages, setMessages] = useState([]);
  const [turn, setTurn] = useState(null);
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [now, setNow] = useState(() => Date.now());
  const endRef = useRef(null);

  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 30000);
    return () => clearInterval(id);
  }, []);
  useEffect(() => { endRef.current?.scrollIntoView?.({ block: 'nearest' }); }, [messages.length]);

  const view = conversationView(turn, now);

  const send = async (restart = false) => {
    const message = text.trim();
    if (!message || busy) return;
    setBusy(true);
    onError(null);
    try {
      const r = await plansApi.contextTurn(articleId, message, restart);
      setMessages((m) => [...(restart ? [] : m), { role: 'user', text: message }, { role: 'agent', text: r.reply }]);
      setTurn(r);
      setText('');
      if (r.status === 'ready') onReady(r.context);
    } catch (err) {
      onError(describeApiError(err));
    } finally {
      setBusy(false);
    }
  };

  const statusLabel = { open: t('plan.context.status.open'), ready: t('plan.context.status.ready'), failed: t('plan.context.status.failed') };
  const statusBadge = { open: 'badge-running', ready: 'badge-approved', failed: 'badge-error' };
  const ctx = turn?.context;

  return (
    <section className="card" style={card} aria-labelledby="plan-ctx-title">
      <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-3)' }}>
        <h3 id="plan-ctx-title" style={{ margin: 0, flex: 1 }}>{t('plan.context.title')}</h3>
        {view.started && <span className={`badge ${statusBadge[view.status]}`}>{statusLabel[view.status]}</span>}
      </div>
      <p style={muted}>{t('plan.context.intro')}</p>

      <div role="log" aria-live="polite" style={{
        maxHeight: 280, overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: 'var(--space-2)',
      }}>
        {messages.map((m, i) => (
          <div key={i} style={{
            alignSelf: m.role === 'user' ? 'flex-end' : 'flex-start', maxWidth: '85%',
            padding: 'var(--space-2) var(--space-3)', borderRadius: 'var(--radius-md)',
            background: m.role === 'user' ? 'var(--brand-tint)' : 'var(--bg-inset)',
            fontSize: 'var(--font-size-sm)', whiteSpace: 'pre-wrap',
          }}>
            <div style={muted}>{m.role === 'user' ? t('plan.context.you') : t('plan.context.agent')}</div>
            {m.text}
          </div>
        ))}
        <div ref={endRef} />
      </div>

      {view.started && (
        <div style={{ ...muted, display: 'flex', gap: 'var(--space-4)', flexWrap: 'wrap' }}>
          <span>{t('plan.context.turns', { used: turn.turns_used, max: turn.max_turns })}</span>
          {view.status === 'open' && !view.expired && (
            <span>{t('plan.context.expiresAt', { time: formatDate(asUtc(turn.expires_at), { timeStyle: 'short' }), minutes: view.minutesLeft })}</span>
          )}
        </div>
      )}
      {view.expired && <div role="alert" style={{ ...muted, color: 'var(--error)' }}>{t('plan.context.expired')}</div>}
      {turn?.status === 'failed' && (
        <div role="alert" style={{ ...muted, color: 'var(--error)' }}>
          {t('plan.context.failed', { reason: turn.reason || t('plan.context.noReason') })}
        </div>
      )}

      {ctx && turn.status === 'ready' && (
        <dl style={{ margin: 0, fontSize: 'var(--font-size-sm)', display: 'grid', gridTemplateColumns: 'max-content 1fr', gap: 'var(--space-1) var(--space-3)' }}>
          <dt>{t('plan.context.focus')}</dt>
          <dd style={{ margin: 0 }}>{ctx.focus?.value ?? ctx.focus ?? t('plan.context.discarded')}</dd>
          <dt>{t('plan.context.keywords')}</dt>
          <dd style={{ margin: 0 }}>
            {(ctx.keywords || []).map((k) => k?.value ?? k).join(', ') || t('plan.context.discarded')}
          </dd>
          <dt>{t('plan.context.format')}</dt>
          <dd style={{ margin: 0 }}>{ctx.scientific_format?.value ?? ctx.scientific_format ?? t('plan.context.discarded')}</dd>
        </dl>
      )}

      {(!view.started || view.canSend || view.status !== 'open') && (
        <div style={{ display: 'flex', gap: 'var(--space-2)' }}>
          <textarea
            className="input"
            style={{ flex: 1, minHeight: 56 }}
            value={text}
            maxLength={4000}
            disabled={busy || (view.started && view.status === 'open' && !view.canSend)}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) send(view.status !== 'open' && view.started); }}
            placeholder={t('plan.context.placeholder')}
            aria-label={t('plan.context.inputAria')}
          />
          <button
            className="btn btn-primary"
            onClick={() => send(view.started && view.status !== 'open')}
            disabled={busy || !text.trim() || (view.started && view.status === 'open' && !view.canSend)}
            aria-label={t('plan.context.send')}
          >
            <Send size={14} /> {view.started && view.status !== 'open' ? t('plan.context.restart') : t('plan.context.send')}
          </button>
        </div>
      )}
      {view.started && view.status === 'open' && !view.canSend && (
        <button className="btn btn-ghost btn-sm" onClick={() => send(true)} disabled={busy || !text.trim()}>
          <RotateCw size={13} /> {t('plan.context.restart')}
        </button>
      )}
    </section>
  );
}

function RagCard({ plan, onRepropose, busy }) {
  const { t } = useTranslation();
  const rag = ragSummary(plan);
  return (
    <section className="card" style={card} aria-labelledby="plan-rag-title">
      <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-3)' }}>
        <h3 id="plan-rag-title" style={{ margin: 0, flex: 1 }}>{t('plan.rag.title')}</h3>
        {rag.state === 'ready' && <span className="badge badge-approved">{t('plan.rag.ready')}</span>}
        {rag.state === 'missing' && <span className="badge badge-error">{t('plan.rag.missing')}</span>}
        {rag.state === 'unavailable' && <span className="badge badge-pending">{t('plan.rag.unavailable')}</span>}
      </div>
      {rag.state === 'notApplicable' && <p style={muted}>{t('plan.rag.notApplicable')}</p>}
      {rag.state === 'unknown' && <p style={muted}>{t('plan.rag.unknown')}</p>}
      {(rag.state === 'ready' || rag.state === 'missing') && (
        <ul style={{ margin: 0, paddingLeft: 'var(--space-5)', fontSize: 'var(--font-size-sm)' }}>
          <li>{t('plan.rag.sources', { have: rag.verified, need: rag.minSources })}</li>
          <li>{t('plan.rag.fragments', { have: rag.fragments, need: rag.minFragments })}</li>
        </ul>
      )}
      {(rag.messages || []).map((m) => <div key={m} style={{ fontSize: 'var(--font-size-sm)' }}>{m}</div>)}
      {(rag.actions || []).length > 0 && (
        <div>
          <div style={{ ...muted, marginBottom: 'var(--space-1)' }}>{t('plan.rag.actions')}</div>
          <ul style={{ margin: 0, paddingLeft: 'var(--space-5)', fontSize: 'var(--font-size-sm)' }}>
            {rag.actions.map((a) => <li key={a}>{a}</li>)}
          </ul>
          <div style={{ display: 'flex', gap: 'var(--space-2)', marginTop: 'var(--space-2)' }}>
            <Link className="btn btn-secondary btn-sm" to="/dashboard/documents">
              <Plus size={13} /> {t('plan.rag.addDocuments')}
            </Link>
            <button className="btn btn-ghost btn-sm" onClick={onRepropose} disabled={busy}>
              <RotateCw size={13} /> {t('plan.rag.recheck')}
            </button>
          </div>
        </div>
      )}
    </section>
  );
}

function TraceCard({ articleId, refreshKey }) {
  const { t, formatDate } = useTranslation();
  const [open, setOpen] = useState(false);
  const [trace, setTrace] = useState(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    if (!open) return;
    let vivo = true;
    setError(false);
    plansApi.getTrace(articleId).then((r) => { if (vivo) setTrace(r); }).catch(() => { if (vivo) setError(true); });
    return () => { vivo = false; };
  }, [open, articleId, refreshKey]);

  return (
    <section className="card" style={card}>
      <button type="button" className="btn btn-ghost" onClick={() => setOpen((v) => !v)} aria-expanded={open}
        style={{ justifyContent: 'flex-start' }}>
        {open ? <ChevronDown size={15} /> : <ChevronRight size={15} />}
        <strong>{t('plan.trace.title')}</strong>
      </button>
      {open && error && <div role="alert" style={{ ...muted, color: 'var(--error)' }}>{t('plan.trace.error')}</div>}
      {open && trace && trace.steps.length === 0 && <p style={muted}>{t('plan.trace.empty')}</p>}
      {open && trace && trace.steps.length > 0 && (
        <ol style={{ margin: 0, paddingLeft: 'var(--space-5)', fontSize: 'var(--font-size-sm)', display: 'flex', flexDirection: 'column', gap: 'var(--space-2)' }}>
          {trace.steps.map((s, i) => (
            <li key={`${s.source}-${s.id || s.step}-${i}`}>
              <span className={`badge ${s.source === 'plan' ? 'badge-pending' : 'badge-running'}`}>
                {s.source === 'plan' ? t('plan.trace.sourcePlan') : t('plan.trace.sourceRun')}
              </span>{' '}
              <strong>{s.source === 'plan' ? t(`plan.trace.step.${s.step}`, {}) : agentLabel(s.agent_name)}</strong>
              <span style={muted}> {formatDate(asUtc(s.when), { dateStyle: 'short', timeStyle: 'short' })}</span>
              {s.model && <span style={muted}> {s.model}</span>}
              {s.source === 'run' && <span style={muted}> {s.status}</span>}
              {s.source === 'plan' && s.outcome && <span style={muted}> {s.outcome}</span>}
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}

export default function PlanPage() {
  const { id: articleId } = useParams();
  const navigate = useNavigate();
  const location = useLocation();
  const { t } = useTranslation();

  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(null);
  const [plan, setPlan] = useState(null);
  const [title, setTitle] = useState('');
  const [draft, setDraft] = useState([]);
  const [models, setModels] = useState([]);
  const [contextReady, setContextReady] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(
    location.state?.launchDenied ? { kind: 'revalidation', status: 409, ...location.state.launchDenied } : null,
  );
  const [traceKey, setTraceKey] = useState(0);
  const [toAdd, setToAdd] = useState('');

  const routes = planRoutes();
  const catalog = useMemo(() => agentIds(), []);

  const load = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    try {
      const [p, trace] = await Promise.all([plansApi.getPlan(articleId), plansApi.getPlanExplain(articleId)]);
      setPlan(p);
      setContextReady(Boolean(p));
      setDraft(draftFromPlan(p));
      setTitle(trace?.title || '');
    } catch (err) {
      setLoadError(describeApiError(err));
    } finally {
      setLoading(false);
    }
  }, [articleId]);

  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    agentsApi.getModels().then((r) => setModels(r?.models || [])).catch(() => setModels([]));
  }, []);

  const run = async (fn) => {
    setBusy(true);
    setError(null);
    try {
      return await fn();
    } catch (err) {
      setError(describeApiError(err));
      return null;
    } finally {
      setBusy(false);
    }
  };

  const adopt = (p) => { setPlan(p); setDraft(draftFromPlan(p)); setTraceKey((k) => k + 1); };

  const propose = () => run(async () => {
    const p = await plansApi.propose(articleId, {});
    adopt(p);
    toast.success(t('plan.toast.proposed'));
  });

  const save = () => run(async () => {
    const p = await plansApi.edit(articleId, plan.id, editPayload(draft));
    adopt(p);
    toast.success(t('plan.toast.saved'));
  });

  const approve = () => run(async () => {
    const p = await plansApi.approve(articleId, plan.id);
    adopt(p);
    toast.success(t('plan.toast.approved'));
  });

  const launch = () => {
    if (!routes) return;
    navigate(routes.execution(articleId), {
      state: {
        flowSequence: planAgentNames(plan), planId: plan.id,
        agentSettings: {}, keywords: [], contextDescription: '', articleOutline: '',
      },
    });
  };

  const dirty = plan ? isDirty(plan, draft) : false;
  const failed = plan ? failedRules(plan) : [];
  const warnings = plan ? warningIssues(plan) : [];
  const proposed = plan?.status === 'proposed';
  const approved = plan?.status === 'approved';
  const canApprove = proposed && !dirty && plan.ready_to_launch;
  const addable = addableAgents(catalog, draft);

  return (
    <div className="page-body">
      <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-3)', marginBottom: 'var(--space-5)' }}>
        {routes && (
          <Link className="btn btn-ghost btn-sm btn-icon" to={routes.detail(articleId)} aria-label={t('plan.back')}>
            <ArrowLeft size={15} />
          </Link>
        )}
        <div style={{ flex: 1 }}>
          <h2 style={{ margin: 0 }}>{t('plan.title')}</h2>
          <p style={{ ...muted, margin: 0 }}>{title || t('plan.subtitle')}</p>
        </div>
      </div>

      <AsyncState loading={loading} error={loadError?.message || (loadError ? t('plan.error.other') : null)}
        isEmpty={false} onRetry={load} loadingLabel={t('plan.loading')}>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-4)' }}>
          <ErrorBox error={error} />
          <ContextChat articleId={articleId} onReady={() => setContextReady(true)} onError={setError} />

          <section className="card" style={card} aria-labelledby="plan-plan-title">
            <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-3)' }}>
              <h3 id="plan-plan-title" style={{ margin: 0, flex: 1 }}>{t('plan.plan.title')}</h3>
              {plan && <span className={`badge ${approved ? 'badge-approved' : 'badge-pending'}`}>{t(`plan.plan.status.${plan.status}`)}</span>}
              <button className="btn btn-secondary btn-sm" onClick={propose} disabled={busy || !contextReady}
                title={contextReady ? undefined : t('plan.plan.needContext')}>
                <Sparkles size={13} /> {plan ? t('plan.plan.reproposal') : t('plan.plan.propose')}
              </button>
            </div>
            {!contextReady && <p style={muted}>{t('plan.plan.needContext')}</p>}

            {!plan && (
              <EmptyState icon={<ListChecks size={26} />} title={t('plan.plan.emptyTitle')}
                description={t('plan.plan.emptyDescription')} />
            )}

            {plan && (
              <>
                {plan.plan?.rationale && <p style={{ fontSize: 'var(--font-size-sm)' }}>{plan.plan.rationale}</p>}
                <ol style={{ listStyle: 'none', margin: 0, padding: 0, display: 'flex', flexDirection: 'column', gap: 'var(--space-2)' }}>
                  {draft.map((a, i) => {
                    const meta = agentMeta(a.agent);
                    const rec = recommendationFor(plan, a.agent);
                    return (
                      <li key={a.agent} style={{
                        display: 'flex', alignItems: 'center', gap: 'var(--space-3)', flexWrap: 'wrap',
                        padding: 'var(--space-2) var(--space-3)', border: '1px solid var(--border-subtle)',
                        borderRadius: 'var(--radius-md)',
                      }}>
                        <span style={{ ...muted, width: 20 }}>{i + 1}</span>
                        <div style={{ flex: 1, minWidth: 160 }}>
                          <div style={{ fontWeight: 600, fontSize: 'var(--font-size-sm)' }}>{meta.emoji} {agentLabel(a.agent)}</div>
                          {a.reason && <div style={muted}>{a.reason}</div>}
                          {rec && (
                            <div style={muted}>
                              {rec.model
                                ? t('plan.plan.recommended', { model: rec.model, reason: rec.reason })
                                : t('plan.plan.noRecommendation', { reason: rec.reason })}
                              {rec.warning && <span style={{ color: 'var(--warning)' }}> {rec.warning}</span>}
                            </div>
                          )}
                        </div>
                        <select className="input" style={{ maxWidth: 190 }} value={a.model || ''} disabled={!proposed || busy}
                          onChange={(e) => setDraft((d) => setModelAt(d, i, e.target.value))}
                          aria-label={t('plan.plan.modelAria', { agent: agentLabel(a.agent) })}>
                          <option value="">{t('plan.plan.defaultModel')}</option>
                          {a.model && !models.includes(a.model) && <option value={a.model}>{a.model}</option>}
                          {models.map((m) => <option key={m} value={m}>{m}</option>)}
                        </select>
                        <div style={{ display: 'flex', gap: 2 }}>
                          <button className="btn btn-ghost btn-sm btn-icon" disabled={!proposed || busy || i === 0}
                            onClick={() => setDraft((d) => moveBy(d, i, -1))} aria-label={t('plan.plan.moveUp', { agent: agentLabel(a.agent) })}>
                            <ArrowUp size={14} />
                          </button>
                          <button className="btn btn-ghost btn-sm btn-icon" disabled={!proposed || busy || i === draft.length - 1}
                            onClick={() => setDraft((d) => moveBy(d, i, 1))} aria-label={t('plan.plan.moveDown', { agent: agentLabel(a.agent) })}>
                            <ArrowDown size={14} />
                          </button>
                          <button className="btn btn-ghost btn-sm btn-icon" disabled={!proposed || busy}
                            onClick={() => setDraft((d) => removeAt(d, i))} aria-label={t('plan.plan.remove', { agent: agentLabel(a.agent) })}>
                            <Trash2 size={14} style={{ color: 'var(--status-error)' }} />
                          </button>
                        </div>
                      </li>
                    );
                  })}
                </ol>

                {proposed && addable.length > 0 && (
                  <div style={{ display: 'flex', gap: 'var(--space-2)' }}>
                    <select className="input" value={toAdd} onChange={(e) => setToAdd(e.target.value)}
                      aria-label={t('plan.plan.addAria')} style={{ maxWidth: 240 }}>
                      <option value="">{t('plan.plan.addPlaceholder')}</option>
                      {addable.map((id) => <option key={id} value={id}>{agentLabel(id)}</option>)}
                    </select>
                    <button className="btn btn-secondary btn-sm" disabled={!toAdd || busy}
                      onClick={() => { setDraft((d) => addAgent(d, toAdd)); setToAdd(''); }}>
                      <Plus size={13} /> {t('plan.plan.add')}
                    </button>
                  </div>
                )}

                {failed.length > 0 && (
                  <div role="alert" style={{ fontSize: 'var(--font-size-sm)', color: 'var(--error)' }}>
                    <strong><AlertTriangle size={13} /> {t('plan.plan.notValid')}</strong>
                    <ul style={{ margin: 'var(--space-1) 0 0', paddingLeft: 'var(--space-5)' }}>
                      {failed.map((r) => (
                        <li key={r.rule}><code>{r.rule}</code>: {(r.messages || []).join(' ')}</li>
                      ))}
                    </ul>
                  </div>
                )}
                {warnings.length > 0 && (
                  <ul style={{ margin: 0, paddingLeft: 'var(--space-5)', fontSize: 'var(--font-size-sm)', color: 'var(--warning)' }}>
                    {warnings.map((w, i) => <li key={`${w.code}-${i}`}>{w.message}</li>)}
                  </ul>
                )}
                {dirty && <p style={muted}>{t('plan.plan.unsaved')}</p>}

                <div style={{ display: 'flex', gap: 'var(--space-2)', flexWrap: 'wrap' }}>
                  <button className="btn btn-secondary" onClick={save} disabled={!proposed || !dirty || draft.length === 0 || busy}>
                    <Save size={14} /> {t('plan.plan.save')}
                  </button>
                  <button className="btn btn-primary" onClick={approve} disabled={!canApprove || busy}>
                    <CheckCircle size={14} /> {t('plan.plan.approve')}
                  </button>
                  <button className="btn btn-primary" onClick={launch} disabled={!approved || busy || !routes}>
                    <Play size={14} /> {t('plan.plan.launch')}
                  </button>
                </div>
                <p style={muted}>
                  {approved ? t('plan.plan.launchHint') : t('plan.plan.approveHint')}
                </p>
                {plan.status === 'superseded' && <p style={muted}>{t('plan.plan.superseded')}</p>}
              </>
            )}
          </section>

          {plan && <RagCard plan={plan} onRepropose={propose} busy={busy || !contextReady} />}
          <TraceCard articleId={articleId} refreshKey={traceKey} />
        </div>
      </AsyncState>
    </div>
  );
}
