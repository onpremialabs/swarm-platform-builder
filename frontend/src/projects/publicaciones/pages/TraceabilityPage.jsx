import React, { useCallback, useEffect, useRef, useState } from 'react';
import { agentMeta } from '../catalog';
import { EmptyState } from '../../../platform/components/ui/states';
import { Navigate, useParams, useLocation, useNavigate } from 'react-router-dom';
import ReactMarkdown from 'react-markdown';
import {
  CheckCircle, XCircle, Clock, Loader, ArrowLeft, FileText, UserPlus,
  Square, Upload, Play, AlertTriangle, BarChart2, GitBranch, Activity,
  ShieldCheck, ShieldAlert, Download, Info,
} from 'lucide-react';
import { agentsApi } from '../../../platform/api/agents';
import { useArticleStore } from '../store/articleStore';
import toast from 'react-hot-toast';
import { agentLabel, CRITERION_LABELS } from '../gate';
import ExplainPanel from '../../../platform/components/explain/ExplainPanel';
import { tr, useT } from '../i18n/useT';
import { isAbstainedEvent, isAbstainedDone, abstentionNotice, settleUnrunSteps, isCoverageGapEvent, coverageGapSections, mergeCoverageGaps } from '../pipelineEvents';
import { paperRunFields, runErrorCode } from '../../../platform/paperRun';
import CoverageGapPanel from '../components/CoverageGapPanel';

// ─── Helpers ────────────────────────────────────────────────────────────────

function formatDuration(ms) {
  if (!ms || ms <= 0) return '—';
  if (ms < 1000) return `${Math.round(ms)} ms`;
  const s = ms / 1000;
  if (s < 60) return `${s.toFixed(1).replace('.', ',')} s`;
  return `${Math.floor(s / 60)} min ${Math.round(s % 60)} s`;
}

function formatDurationLive(ms) {
  if (!ms || ms <= 0) return '0 s';
  const s = Math.floor(ms / 1000);
  if (s < 60) return `${s} s`;
  return `${Math.floor(s / 60)} min ${s % 60} s`;
}

const STATUS_KEYS = ['waiting', 'running', 'completed', 'abstained', 'not_run', 'failed'];

/** Color del agente según el catálogo del proyecto; el de marca si no está. */
const agentColor = (name) => agentMeta(name)?.color || 'var(--brand)';

// ─── Gráfico de barras SVG ───────────────────────────────────────────────────

function BarChart({ data, unit }) {
  const { t } = useT();
  if (!data || data.length === 0) return (
    <div style={{ color: 'var(--text-muted)', fontSize: 'var(--font-size-xs)', padding: '12px 0' }}>{t('traceability.noData')}</div>
  );
  const max = Math.max(...data.map(d => d.value), 1);
  const barH = 22, gap = 10, labelW = 90, chartW = 180;
  const totalH = data.length * (barH + gap);
  return (
    <svg width="100%" viewBox={`0 0 ${labelW + chartW + 80} ${totalH}`} style={{ overflow: 'visible' }}>
      {data.map((d, i) => {
        const y = i * (barH + gap);
        const barW = Math.max(2, (d.value / max) * chartW);
        const displayVal = unit === 'ms' ? formatDuration(d.value) : d.value.toLocaleString('es-ES');
        return (
          <g key={d.name}>
            <text x={labelW - 6} y={y + barH * 0.72} textAnchor="end"
              fontSize="11" fill="var(--text-secondary)" fontFamily="var(--font-sans)">
              {d.label || d.name}
            </text>
            <rect x={labelW} y={y} width={barW} height={barH}
              fill={agentColor(d.name)} rx="4" opacity="0.9" />
            <text x={labelW + barW + 6} y={y + barH * 0.72}
              fontSize="11" fill="var(--text-muted)" fontFamily="var(--font-sans)">
              {displayVal}
            </text>
          </g>
        );
      })}
    </svg>
  );
}

function MetricTile({ icon, label, value, color }) {
  return (
    <div className="trace-metric-tile">
      <span className="trace-metric-icon" style={{ color: color || 'var(--brand)' }}>{icon}</span>
      <div>
        <div className="trace-metric-label">{label}</div>
        <div className="trace-metric-value">{value}</div>
      </div>
    </div>
  );
}

// ─── Componente principal ────────────────────────────────────────────────────

export default function TraceabilityPage() {
  const { articleId } = useParams();
  const location = useLocation();
  return location.state?.flowSequence?.length
    ? <LiveTraceabilityPage />
    : <Navigate to={`/dashboard/articles/${articleId}/observability`} replace />;
}

function LiveTraceabilityPage() {
  const { t } = useT();
  const stepStatusLabel = (status) => (STATUS_KEYS.includes(status) ? t(`traceability.status.${status}`) : status);
  const { articleId } = useParams();
  const location = useLocation();
  const navigate = useNavigate();
  const { fetchArticle, assignReviewer } = useArticleStore();

  const flowSequence       = location.state?.flowSequence || [];
  const returnToTraceability = location.state?.returnTo === '/dashboard/traceability' || flowSequence.length === 0;
  const agentSettings      = location.state?.agentSettings || {};
  const runKeywords        = location.state?.keywords || [];
  const contextDescription = location.state?.contextDescription || '';
  const articleOutline     = location.state?.articleOutline || '';
  // SPEC-046: tipo y componentes elegidos en el modal; una reejecución desde aquí usa los mismos.
  const paperFields        = paperRunFields(location.state);
  // AC10: secciones sin evidencia que avisó el Investigador (el pipeline no se pausa por ello).
  const [coverageGaps, setCoverageGaps] = useState([]);

  // ── Estado de ejecución ──
  const [steps, setSteps] = useState(
    flowSequence.map(id => ({ id, status: 'waiting', output: '' }))
  );
  // iterationCount: cuántas veces ha arrancado cada agente — detecta el bucle revisor→redactor.
  const [iterationCount, setIterationCount] = useState({});
  const [logs, setLogs]         = useState([]);
  const [preview, setPreview]   = useState('');
  const [done, setDone]         = useState(false);
  const [pipelineFailed, setPipelineFailed] = useState(false);
  const [canResume, setCanResume]           = useState(false);
  const [cancelled, setCancelled]           = useState(false);
  // SPEC-034/AC13: el Investigador se abstuvo y el motor detuvo el flujo. No es completada.
  const [abstained, setAbstained]           = useState(false);
  const [cancelling, setCancelling]         = useState(false);
  const [runCount, setRunCount]             = useState(0);
  const [hasPublicador]                     = useState(flowSequence.includes('publicador'));
  const [reviewerEmail, setReviewerEmail]   = useState('');
  const [assigning, setAssigning]           = useState(false);
  const [pendingDecision, setPendingDecision] = useState(null);
  const [gateNotice, setGateNotice]           = useState(null);
  const [decisionBusy, setDecisionBusy]       = useState(false);
  const [agentTimings, setAgentTimings]       = useState({});
  const [elapsed, setElapsed]                 = useState('—');
  const [startTimeMs, setStartTimeMs]         = useState(null);
  const [executionDate, setExecutionDate]     = useState(null);

  // ── Estado de trazabilidad ──
  const [activeTab, setActiveTab]       = useState('realtime');
  const [traceData, setTraceData]       = useState(null);
  const [traceLoading, setTraceLoading] = useState(false);
  const [traceRefreshKey, setTraceRefreshKey] = useState(0);

  // ── Integridad (SPEC-029 / T17.3, T17.6) ──
  const [integrity, setIntegrity]           = useState(null);
  const [integrityLoading, setIntegrityLoading] = useState(false);
  const [integrityError, setIntegrityError] = useState(null);
  const [exporting, setExporting]           = useState(false);

  // ── Refs ──
  const sourceInputRef  = useRef(null);
  const logsEndRef      = useRef(null);
  const evtSourceRef    = useRef(null);
  const pipelineStarted = useRef(false);
  const resumeRef       = useRef(false);
  const currentAgentRef = useRef(null);
  const startTimeMsRef  = useRef(null);

  const hasFailedSteps      = steps.some(s => s.status === 'failed');
  const isGeneratingPreview = !done && steps.some(s => s.status === 'running');

  const markStepStatus = (agentId, status, output = undefined) =>
    setSteps(cur => cur.map(s =>
      s.id !== agentId ? s : (output === undefined ? { ...s, status } : { ...s, status, output })
    ));

  const addLog = (msg, type = '', agent = null) =>
    setLogs(l => [...l, { msg, type, agent, ts: new Date().toLocaleTimeString(), tsMs: Date.now() }]);

  // ── Timer de duración ──
  useEffect(() => {
    if (!startTimeMs || done) return;
    const id = setInterval(() => setElapsed(formatDurationLive(Date.now() - startTimeMs)), 1000);
    return () => clearInterval(id);
  }, [startTimeMs, done]);

  useEffect(() => { logsEndRef.current?.scrollIntoView({ behavior: 'smooth' }); }, [logs]);

  // Si el stream se corta tras `abstained` sin llegar el `done`, los pasos que no corrieron
  // tampoco deben quedarse «pendientes».
  useEffect(() => {
    if (done && abstained) setSteps(settleUnrunSteps);
  }, [done, abstained]);

  // ── Carga de trazas ──
  const loadTrace = useCallback(async () => {
    if (!articleId) return;
    setTraceLoading(true);
    try {
      const data = await agentsApi.getExplain(articleId);
      setTraceData(data);
    } catch { /* mejor-esfuerzo: traza en modo degradado, la vista queda vacía */ }
    finally { setTraceLoading(false); }
  }, [articleId]);

  // Cargar al montar si no hay pipeline activo (modo "Ver trazabilidad")
  useEffect(() => {
    if (flowSequence.length === 0) loadTrace();
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // Recargar al finalizar + incrementar key de ExplainPanel
  useEffect(() => {
    if (done) {
      setTraceRefreshKey(k => k + 1);
      loadTrace();
    }
  }, [done, loadTrace]);

  const loadIntegrity = useCallback(async () => {
    if (!articleId) return;
    setIntegrityLoading(true);
    setIntegrityError(null);
    try {
      setIntegrity(await agentsApi.getIntegrity(articleId));
    } catch (e) {
      // No es mejor-esfuerzo: si la verificación no se pudo hacer hay que
      // decirlo. Enseñar «sin problemas» cuando no se comprobó nada sería la
      // confianza infundada que T17.6 existe para evitar.
      setIntegrityError(e?.response?.data?.detail || tr('traceability.integrity.verifyFailed'));
    } finally {
      setIntegrityLoading(false);
    }
  }, [articleId]);

  const handleExport = async () => {
    setExporting(true);
    try { await agentsApi.downloadExport(articleId, 'last'); }
    catch { toast.error(t('traceability.exportError')); }
    finally { setExporting(false); }
  };

  // Cargar al entrar a métricas si aún no hay datos
  useEffect(() => {
    if (activeTab === 'metrics' && !traceData && !traceLoading) loadTrace();
    if (activeTab === 'integrity' && !integrity && !integrityLoading) loadIntegrity();
  }, [activeTab, traceData, traceLoading, loadTrace]);

  // Fallback preview
  useEffect(() => {
    // mejor-esfuerzo: preview al completar; si falla, el texto se carga al reabrir el artículo
    if (done && !preview)
      fetchArticle(articleId).then(art => { if (art?.body) setPreview(art.body); }).catch(() => {});
  }, [done]); // eslint-disable-line react-hooks/exhaustive-deps

  // ── SSE ──
  useEffect(() => {
    if (!articleId) return;
    let isCancelled = false;
    let evtSource;

    (async () => {
      let ticket;
      try { const res = await agentsApi.getStreamTicket(articleId); ticket = res?.ticket; }
      catch { addLog(tr('traceability.log.authFailed'), 'error'); return; }
      if (isCancelled || !ticket) return;

      evtSource = new EventSource(agentsApi.getStreamUrl(articleId, ticket));
      evtSourceRef.current = evtSource;

      evtSource.onmessage = (e) => {
        try {
          const data = JSON.parse(e.data);

          if (data.type === 'agent_start') {
            if (!startTimeMsRef.current) {
              const now = Date.now();
              startTimeMsRef.current = now;
              setStartTimeMs(now);
              setExecutionDate(new Date().toLocaleString('es-ES', {
                day: '2-digit', month: 'short', year: 'numeric',
                hour: '2-digit', minute: '2-digit',
              }));
            }
            currentAgentRef.current = data.agent;
            // Rastrear iteraciones del bucle revisor→redactor (T18.6 AC4)
            setIterationCount(prev => {
              const count = (prev[data.agent] || 0) + 1;
              if (data.agent === 'redactor' && count > 1) {
                // Segunda vuelta o más: informar explícitamente al usuario (AC4)
                addLog(tr('traceability.log.writerPass', { count }), 'warn', data.agent);
              } else {
                addLog(tr('traceability.log.started', { agent: data.agent }), 'info', data.agent);
              }
              return { ...prev, [data.agent]: count };
            });
            setAgentTimings(prev => ({ ...prev, [data.agent]: { startMs: Date.now(), durationMs: null } }));
            markStepStatus(data.agent, 'running');
            if (data.agent === 'redactor' || data.agent === 'formateador') setPreview('');

          } else if (data.type === 'token') {
            setPreview(cur => cur + data.token);

          } else if (data.type === 'agent_end') {
            setAgentTimings(prev => {
              const ag = prev[data.agent] || {};
              return { ...prev, [data.agent]: { ...ag, durationMs: ag.startMs ? Date.now() - ag.startMs : null } };
            });
            currentAgentRef.current = null;
            markStepStatus(data.agent, 'completed', data.output);
            addLog(tr('traceability.log.completed', { agent: data.agent }), 'success', data.agent);
            const draftText = data.draft_text || data.output?.draft_text;
            const fmtText   = data.formatted_text || data.output?.formatted_text;
            if (draftText) setPreview(draftText);
            if (fmtText)   setPreview(fmtText);

          } else if (data.type === 'agent_error') {
            setAgentTimings(prev => {
              const ag = prev[data.agent] || {};
              return { ...prev, [data.agent]: { ...ag, durationMs: ag.startMs ? Date.now() - ag.startMs : null } };
            });
            currentAgentRef.current = null;
            markStepStatus(data.agent, 'failed');
            addLog(`${data.agent}: ${data.error}`, 'error', data.agent);

          } else if (data.type === 'await_decision') {
            setPendingDecision(data);
            addLog(tr('traceability.log.awaitDecision'), 'warn', currentAgentRef.current);

          } else if (data.type === 'decision_resolved') {
            setPendingDecision(null);
            setDecisionBusy(false);
            addLog(tr('traceability.log.decisionSent'), 'info', null);

          } else if (isCoverageGapEvent(data)) {
            setCoverageGaps((current) => mergeCoverageGaps(current, coverageGapSections(data)));
            addLog(tr('execution.log.coverageGap', { count: coverageGapSections(data).length }), 'warn', null);

          } else if (data.type === 'gate_failed') {
            setGateNotice({ kind: 'gate_failed', blockers: data.blockers || [] });
            addLog(tr('traceability.log.gateBlocks'), 'error', null);

          } else if (data.type === 'requires_human_review') {
            setGateNotice({ kind: 'requires_human_review', score: data.score, feedback: data.feedback || [] });
            addLog(tr('traceability.log.humanReview'), 'warn', null);

          } else if (isAbstainedEvent(data)) {
            // SPEC-034/AC7: sin fuentes verificadas suficientes el Investigador se abstiene
            // y el pipeline se detiene; el aviso dice qué falta y cómo resolverlo.
            setGateNotice(abstentionNotice(data));
            setAbstained(true);
            markStepStatus(data.agent, 'abstained');
            addLog(tr('execution.log.abstained'), 'warn', data.agent);

          } else if (data.type === 'log') {
            addLog(data.message, data.level || 'info', currentAgentRef.current);

          } else if (isAbstainedDone(data)) {
            // SPEC-034/AC13: el motor detuvo el flujo; ni «completado» ni «Ver artículo».
            setDone(true);
            setPipelineFailed(false);
            setAbstained(true);
            setGateNotice(abstentionNotice(data));
            setSteps(settleUnrunSteps);
            setElapsed(formatDurationLive(Date.now() - (startTimeMsRef.current || Date.now())));
            addLog(tr('execution.log.stoppedAbstained'), 'warn', null);
            evtSource.close();

          } else if (data.type === 'done') {
            setDone(true);
            setPipelineFailed(false);
            setElapsed(formatDurationLive(Date.now() - (startTimeMsRef.current || Date.now())));
            addLog(tr('traceability.log.pipelineDone'), 'success', null);
            // mejor-esfuerzo: preview post-ejecución; si falla, el texto se carga al reabrir el artículo
            fetchArticle(articleId).then(art => { if (art?.body) setPreview(art.body); }).catch(() => {});
            evtSource.close();

          } else if (data.type === 'done_error') {
            setDone(true);
            setPipelineFailed(true);
            setCanResume(data.can_resume !== false);
            setElapsed(formatDurationLive(Date.now() - (startTimeMsRef.current || Date.now())));
            addLog(tr('traceability.log.pipelineFailed', { error: data.error || tr('traceability.log.unknownError') }), 'error', null);
            evtSource.close();

          } else if (data.type === 'cancelled') {
            setDone(true);
            setCancelled(true);
            addLog(tr('traceability.log.cancelled'), 'warn', null);
            evtSource.close();
          }
        // mejor-esfuerzo: evento SSE malformado, descartado sin interrumpir el stream
        } catch { }
      };

      evtSource.onerror = () => {
        evtSource.close();
        setDone(true);
        // mejor-esfuerzo: preview en error de SSE; si falla, el texto se carga al reabrir el artículo
        fetchArticle(articleId).then(art => { if (art?.body) setPreview(p => p || art.body); }).catch(() => {});
      };
    })();

    return () => {
      isCancelled = true;
      if (evtSource) evtSource.close();
      else if (evtSourceRef.current) evtSourceRef.current.close();
    };
  }, [articleId, runCount]); // eslint-disable-line react-hooks/exhaustive-deps

  // ── Disparar pipeline ──
  useEffect(() => {
    if (flowSequence.length > 0 && !pipelineStarted.current) {
      pipelineStarted.current = true;
      const isResume = resumeRef.current;
      resumeRef.current = false;
      const payload = {
        flow_sequence: flowSequence, agent_settings: agentSettings,
        keywords: runKeywords, context_description: contextDescription,
        article_outline: articleOutline, ...paperFields,
      };
      const request = isResume ? agentsApi.resume(articleId, payload) : agentsApi.run(articleId, payload);
      request.then((res) => {
        // Avisos que no bloquean (#732), p. ej. el modelo del juez de citas sin descargar.
        (res?.warnings || []).forEach((w) => { addLog(w, 'warn', null); toast(w, { duration: 10000 }); });
      }).catch((err) => {
        // Modelos sin descargar (#732): no se lanzó nada; se dice cuáles faltan.
        if (err?.response?.data?.detail?.code === 'missing_models') {
          const { message } = err.response.data.detail;
          evtSourceRef.current?.close();
          setDone(true);
          setPipelineFailed(true);
          addLog(message, 'error', null);
          toast.error(message, { duration: 15000 });
          return;
        }
        // El servidor rechazó el tipo o la lista (AC8): no corrió ningún agente; se dice por qué.
        const rejected = runErrorCode(err);
        if (rejected) {
          const message = tr(`execution.paperRunError.${rejected}`);
          evtSourceRef.current?.close();
          setDone(true);
          setPipelineFailed(true);
          addLog(message, 'error', null);
          toast.error(message, { duration: 15000 });
          return;
        }
        toast.error(tr(isResume ? 'traceability.resumeError' : 'traceability.startError'));
      });
    }
  }, [runCount]); // eslint-disable-line react-hooks/exhaustive-deps

  // ── Acciones ──
  const handleCancel = async () => {
    setCancelling(true);
    try { await agentsApi.cancel(articleId); }
    catch (err) { if (err?.response?.status !== 409) toast.error(t('traceability.cancelError')); }
    finally { setCancelling(false); }
  };

  const handleRerun = () => {
    setCoverageGaps([]);
    setSteps(flowSequence.map(id => ({ id, status: 'waiting', output: '' })));
    setLogs([]); setPreview(''); setDone(false); setPipelineFailed(false);
    setCanResume(false); setCancelled(false); setCancelling(false);
    setAbstained(false); setGateNotice(null);
    setAgentTimings({}); setStartTimeMs(null); setElapsed('—');
    setTraceData(null); startTimeMsRef.current = null;
    resumeRef.current = false; pipelineStarted.current = false;
    setRunCount(c => c + 1);
  };

  const handleResume = () => {
    setSteps(cur => cur.map(s => s.status === 'completed' ? s : { ...s, status: 'waiting', output: '' }));
    setPreview(cur => cur.startsWith('Error:') ? '' : cur);
    setDone(false); setPipelineFailed(false); setCanResume(false);
    setCancelled(false); setCancelling(false); setAbstained(false);
    resumeRef.current = true; pipelineStarted.current = false;
    setRunCount(c => c + 1);
  };

  const handleContinueDecision = async () => {
    setDecisionBusy(true);
    try { await agentsApi.submitDecision(articleId, 'continue'); setPendingDecision(null); }
    catch { toast.error(t('execution.decisionError')); setDecisionBusy(false); }
  };

  const handleUploadSourceClick = () => sourceInputRef.current?.click();

  const onSourceFileSelected = async (e) => {
    const file = e.target.files?.[0]; e.target.value = '';
    if (!file) return;
    setDecisionBusy(true);
    try {
      await agentsApi.uploadRagDocument('investigador', file);
      toast.success(t('execution.sourceAdded', { name: file.name }));
      await agentsApi.submitDecision(articleId, 'add_source');
      setPendingDecision(null);
    } catch (err) {
      toast.error(err?.response?.data?.detail || t('execution.sourceError'));
      setDecisionBusy(false);
    }
  };

  // ── Métricas derivadas ──
  const metricsAgents = (() => {
    if (traceData?.steps?.length) {
      const map = {};
      for (const s of traceData.steps) {
        if (!map[s.agent_name]) map[s.agent_name] = {
          name: s.agent_name, label: agentMeta(s.agent_name)?.label || s.agent_name,
          latencyMs: 0, tokens: 0, status: 'completed',
        };
        map[s.agent_name].latencyMs += s.latency_ms || 0;
        map[s.agent_name].tokens += (s.tokens_in || 0) + (s.tokens_out || 0);
        if (s.status !== 'completed') map[s.agent_name].status = s.status;
      }
      return Object.values(map);
    }
    return Object.entries(agentTimings).map(([name, timing]) => ({
      name, label: agentMeta(name)?.label || name,
      latencyMs: timing.durationMs || 0, tokens: 0,
      status: steps.find(s => s.id === name)?.status || 'waiting',
    }));
  })();

  const totalMs     = traceData?.totals?.latency_ms || metricsAgents.reduce((s, a) => s + a.latencyMs, 0);
  const totalTokens = traceData?.totals
    ? traceData.totals.tokens_in + traceData.totals.tokens_out
    : metricsAgents.reduce((s, a) => s + a.tokens, 0);
  const totalErrors   = traceData?.totals?.failed_steps ?? steps.filter(s => s.status === 'failed').length;
  const completedCnt  = metricsAgents.filter(a => a.status === 'completed').length;
  // AC5: no derivar porcentaje de tokens ni de tiempo — mostrar agentes completados / total (hechos reales).
  const progressLabel = done
    ? t('traceability.progressDone', { done: completedCnt, total: metricsAgents.length || flowSequence.length })
    : metricsAgents.length > 0
      ? t('traceability.progressRunning', { done: completedCnt, total: metricsAgents.length })
      : t('traceability.indeterminate');
  const latencyChart  = metricsAgents.map(a => ({ name: a.name, label: a.label, value: a.latencyMs }));
  const tokensChart   = metricsAgents.map(a => ({ name: a.name, label: a.label, value: a.tokens }));
  const hasMetrics    = metricsAgents.length > 0 || traceData?.available;

  const statusBadge = done && cancelled ? { label: t('traceability.badge.cancelled'), cls: 'badge-pending' }
    : done && pipelineFailed            ? { label: t('traceability.badge.failed'),    cls: 'badge-error' }
    : done && abstained                 ? { label: t('traceability.badge.abstained'), cls: 'badge-pending' }
    : done                              ? { label: t('traceability.status.completed'), cls: 'badge-approved' }
    : flowSequence.length > 0           ? { label: t('traceability.status.running'), cls: 'badge-running' }
    : { label: t('traceability.badge.notRun'), cls: 'badge-draft' };

  // ════════════════════════════════════════════════════════════════════════════
  // RENDER — todos los paneles siempre montados, visibles con display:none/block
  // ════════════════════════════════════════════════════════════════════════════
  return (
    <div className="trace-page">

      {/* CABECERA */}
      <div className="trace-header">
        <button className="btn btn-ghost btn-sm"
          onClick={() => navigate(returnToTraceability ? '/dashboard/traceability' : '/dashboard/flow-designer')}
          style={{ alignSelf: 'flex-start', display: 'flex', alignItems: 'center', gap: 4 }}>
          <ArrowLeft size={13} /> {returnToTraceability ? t('history.backToTraceability') : t('execution.backToDesigner')}
        </button>
        <div style={{ flex: 1 }}>
          <h2 className="trace-title">{t('traceability.title')}</h2>
          <p className="trace-subtitle">
            {t('traceability.subtitle')}
          </p>
        </div>
        <div className="trace-meta-row">
          <span className="trace-meta-item">
            <FileText size={12} /> <code style={{ fontSize: 11 }}>{articleId?.slice(0, 8)}…</code>
          </span>
          {executionDate && <span className="trace-meta-item"><Clock size={12} /> {executionDate}</span>}
          <span className="trace-meta-item"><Clock size={12} /> {elapsed}</span>
        </div>
        <span className={`badge ${statusBadge.cls}`}>{statusBadge.label}</span>
      </div>

      {/* PESTAÑAS — 3 en lugar de 4, sin Logs */}
      <div className="trace-tabs" role="tablist">
        {[
          { id: 'realtime', icon: <Play size={13} />,        label: t('traceability.tabs.realtime') },
          { id: 'traces',   icon: <GitBranch size={13} />,   label: t('history.tabs.steps') },
          { id: 'metrics',  icon: <BarChart2 size={13} />,   label: t('history.tabs.metrics') },
          { id: 'integrity', icon: <ShieldCheck size={13} />, label: t('history.tabs.integrity') },
        ].map(tab => (
          <button key={tab.id} role="tab" aria-selected={activeTab === tab.id}
            className={`trace-tab${activeTab === tab.id ? ' active' : ''}`}
            onClick={() => setActiveTab(tab.id)}>
            {tab.icon} {tab.label}
          </button>
        ))}
      </div>

      {/* CUERPO */}
      <div className="trace-body">

        {/* ─── PANEL IZQUIERDO (siempre montado, mostrado con CSS) ─── */}
        <div className="trace-left-panel">

          {/* ══ TAB 1: EJECUCIÓN EN TIEMPO REAL ══ */}
          <div style={{ display: activeTab === 'realtime' ? undefined : 'none' }}>
            <div className="trace-section-header">
              <div>
                <div className="trace-section-title">{t('traceability.flowStatus')}</div>
                <div className="trace-section-sub">{t('traceability.flowStatusSub')}</div>
              </div>
              {!done && (
                <button className="btn btn-sm btn-secondary" onClick={handleCancel} disabled={cancelling}
                  style={{ color: 'var(--status-error)', borderColor: 'var(--status-error)' }}>
                  <Square size={12} /> {cancelling ? t('execution.cancelling') : t('traceability.stop')}
                </button>
              )}
            </div>

            {/* Secciones sin evidencia y oferta de candidatos (SPEC-046/AC10) */}
            <CoverageGapPanel sections={coverageGaps} done={done && !cancelled} onRerun={handleRerun} />

            {/* Aviso compuerta */}
            {gateNotice?.kind === 'abstained' && (
              <div className="trace-notice trace-notice-warning" role="alert">
                <strong>{t('execution.abstained.title')}</strong>
                {' '}{t('execution.abstained.body')}
                {typeof gateNotice.verified === 'number' && <>{' '}{t('execution.abstained.verified', { verified: gateNotice.verified, min: gateNotice.min })}</>}
                <div style={{ marginTop: 6 }}>{gateNotice.message}</div>
              </div>
            )}
            {gateNotice && gateNotice.kind !== 'abstained' && (
              <div className="trace-notice trace-notice-warning" role="status">
                {gateNotice.kind === 'gate_failed' ? (
                  <>
                    <strong>{t('execution.gate.blocksTitle')}</strong> {t('execution.gate.backToDraft')}
                    <ul style={{ margin: '6px 0 0', paddingLeft: 18 }}>
                      {gateNotice.blockers.map(b => (
                        <li key={b.criterion}>
                          {CRITERION_LABELS[b.criterion] || b.criterion}
                          {b.responsible_agent && <> — <strong>{agentLabel(b.responsible_agent)}</strong></>}
                        </li>
                      ))}
                    </ul>
                  </>
                ) : (
                  <>
                    <strong>{t('execution.humanReview.title')}</strong>
                    {typeof gateNotice.score === 'number' && <>{' '}{t('traceability.score', { score: gateNotice.score })}</>}
                    {gateNotice.feedback.length > 0 && (
                      <ul style={{ margin: '6px 0 0', paddingLeft: 18 }}>
                        {gateNotice.feedback.slice(0, 4).map((f, i) => <li key={i}>{f}</li>)}
                      </ul>
                    )}
                  </>
                )}
              </div>
            )}

            {/* Panel HITL */}
            {pendingDecision && !done && (
              <div className="trace-notice trace-notice-warning">
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 6 }}>
                  <AlertTriangle size={15} style={{ color: 'var(--status-warning)' }} />
                  <span style={{ fontWeight: 600, fontSize: 'var(--font-size-sm)', color: 'var(--status-warning)' }}>
                    {t('execution.coherenceTitle')}
                  </span>
                </div>
                <div style={{ fontSize: 'var(--font-size-xs)', color: 'var(--text-secondary)', marginBottom: 8 }}>
                  {pendingDecision.message || t('traceability.contextRequested')}
                  {typeof pendingDecision.approval_score === 'number' && ` (${pendingDecision.approval_score}/100)`}
                </div>
                {Array.isArray(pendingDecision.feedback) && pendingDecision.feedback.length > 0 && (
                  <ul style={{ margin: '0 0 10px 16px', padding: 0, fontSize: 'var(--font-size-xs)', color: 'var(--text-muted)' }}>
                    {pendingDecision.feedback.slice(0, 4).map((f, i) => <li key={i}>{f}</li>)}
                  </ul>
                )}
                <input ref={sourceInputRef} type="file" accept=".txt,.md,.pdf,.docx" style={{ display: 'none' }} onChange={onSourceFileSelected} />
                <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                  <button className="btn btn-primary btn-sm w-full" onClick={handleUploadSourceClick} disabled={decisionBusy}>
                    <Upload size={13} /> {decisionBusy ? t('execution.processing') : t('execution.uploadSource')}
                  </button>
                  <button className="btn btn-ghost btn-sm w-full" onClick={handleContinueDecision} disabled={decisionBusy}>
                    <Play size={13} /> {t('execution.continueDraft')}
                  </button>
                </div>
              </div>
            )}

            {/* Tarjetas de agentes */}
            <div className="trace-steps-list">
              {steps.map(step => {
                const meta   = agentMeta(step.id) || {};
                const timing = agentTimings[step.id];
                const Icono  = meta.icon;
                // T18.6 AC4: mostrar iteración del bucle cuando un agente se repite
                const loopIter = iterationCount[step.id] || 0;
                const showLoop = loopIter > 1 && (step.id === 'redactor' || step.id === 'revisor');
                return (
                  <div key={step.id} className={`trace-step-card trace-step-${step.status}`}>
                    <div className="trace-step-left">
                      <span className="trace-step-emoji" aria-hidden="true">
                        {Icono
                          ? <Icono size={18} style={{ color: meta.color || 'var(--text-muted)' }} />
                          : (meta.emoji || '🤖')}
                      </span>
                      <div>
                        <div className="trace-step-name">{meta.label || step.id}</div>
                        {showLoop
                          ? <div className="trace-step-desc" style={{ color: 'var(--warning)', fontWeight: 500 }}>
                              {t('traceability.loopPass', { n: loopIter })}
                            </div>
                          : <div className="trace-step-desc">{meta.desc || ''}</div>
                        }
                      </div>
                    </div>
                    <div className="trace-step-right">
                      {timing?.durationMs && (
                        <span className="trace-step-duration">
                          <Clock size={11} /> {formatDuration(timing.durationMs)}
                        </span>
                      )}
                      <span className={`badge ${step.status === 'completed' ? 'badge-approved' : step.status === 'failed' ? 'badge-error' : step.status === 'running' ? 'badge-running' : step.status === 'abstained' ? 'badge-pending' : 'badge-draft'}`}>
                        {stepStatusLabel(step.status)}
                      </span>
                    </div>
                    {/* Barra indeterminada — no se deriva un % de tokens ni de tiempo (T18.6 AC5) */}
                    {step.status === 'running' && (
                      <div className="trace-step-progress-bar">
                        <div className="trace-step-progress-fill animate-pulse" />
                      </div>
                    )}
                  </div>
                );
              })}
            </div>

            {/* Asignar revisor */}
            {done && !hasPublicador && !abstained && (
              <div className="trace-notice trace-notice-info" style={{ marginTop: 'var(--space-4)' }}>
                <div style={{ fontWeight: 600, fontSize: 'var(--font-size-sm)', marginBottom: 8, display: 'flex', alignItems: 'center', gap: 6 }}>
                  <UserPlus size={14} /> {t('execution.assignReviewer')}
                </div>
                <div style={{ display: 'flex', gap: 6 }}>
                  <input className="input" style={{ flex: 1, padding: '6px 10px', fontSize: 'var(--font-size-xs)' }}
                    placeholder={t('execution.reviewerPlaceholder')} value={reviewerEmail}
                    onChange={e => setReviewerEmail(e.target.value.replace('@', ''))}
                    onKeyDown={e => e.key === 'Enter' && handleAssignReviewer()} />
                  <button className="btn btn-primary btn-sm" onClick={handleAssignReviewer} disabled={assigning}>
                    {assigning ? '…' : t('execution.assign')}
                  </button>
                </div>
              </div>
            )}

            {/* Acciones post-ejecución */}
            {done && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-2)', marginTop: 'var(--space-4)' }}>
                <button className="btn btn-secondary w-full" onClick={() => navigate(`/dashboard/articles/${articleId}`)}>
                  <FileText size={14} /> {abstained ? t('execution.viewDraft') : t('execution.viewArticle')}
                </button>
                {abstained && (
                  <button className="btn btn-ghost w-full" onClick={() => navigate('/dashboard/flow-designer')}>
                    <ArrowLeft size={14} /> {t('execution.backToDesigner')}
                  </button>
                )}
                {pipelineFailed && canResume && (
                  <button className="btn btn-primary w-full" onClick={handleResume}>
                    <Play size={14} /> {t('execution.resume')}
                  </button>
                )}
                {cancelled && (
                  <button className="btn btn-primary w-full" onClick={handleRerun}>
                    <Play size={14} /> {t('traceability.rerun')}
                  </button>
                )}
              </div>
            )}

            {/* Terminal de eventos en tiempo real */}
            <div className="trace-section-header" style={{ marginTop: 'var(--space-5)' }}>
              <div className="trace-section-title">{t('traceability.eventsTitle')}</div>
              <span style={{ fontSize: 'var(--font-size-xs)', color: 'var(--text-muted)' }}>
                {t('traceability.eventsCount', { count: logs.length })}
              </span>
            </div>
            <div className="trace-terminal">
              {logs.length === 0 && <span style={{ opacity: 0.5 }}>{t('traceability.waitingEvents')}</span>}
              {logs.slice(-60).map((l, i) => (
                <div key={`${l.tsMs}-${i}`} className={`log-line ${l.type}`}>
                  <span style={{ opacity: 0.5 }}>{l.ts} </span>
                  {l.agent && <span style={{ opacity: 0.7, marginRight: 4 }}>[{l.agent}]</span>}
                  {l.msg}
                </div>
              ))}
              <div ref={logsEndRef} />
            </div>
          </div>

          {/* ══ TAB 2: TRAZAS POR AGENTE ══
              Siempre montado para que ExplainPanel no pierda su estado interno */}
          <div style={{ display: activeTab === 'traces' ? undefined : 'none' }}>
            <div className="trace-section-header">
              <div>
                <div className="trace-section-title">{t('history.tabs.steps')}</div>
                <div className="trace-section-sub">{t('traceability.stepsSub')}</div>
              </div>
              <button className="btn btn-ghost btn-sm" onClick={() => setTraceRefreshKey(k => k + 1)}
                style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
                <Loader size={13} /> {t('history.refresh')}
              </button>
            </div>
            <ExplainPanel key={traceRefreshKey} articleId={articleId} />
          </div>

          {/* ══ TAB 3: MÉTRICAS ══ */}
          <div style={{ display: activeTab === 'metrics' ? undefined : 'none' }}>
            <div className="trace-section-header">
              <div className="trace-section-title">{t('traceability.metricsTitle')}</div>
              {traceLoading && (
                <span style={{ display: 'flex', alignItems: 'center', gap: 4, fontSize: 'var(--font-size-xs)', color: 'var(--text-muted)' }}>
                  <Loader size={12} style={{ animation: 'spin 1s linear infinite' }} /> {t('metrics.loading')}
                </span>
              )}
            </div>

            {!hasMetrics && !traceLoading ? (
              <EmptyState icon={<BarChart2 size={28} />}
                title={t('traceability.noMetricsTitle')}
                description={done ? t('traceability.noTrace') : t('traceability.metricsFilling')} />
            ) : (
              <>
                <div className="trace-metric-row">
                  <MetricTile icon={<Clock size={18} />}        label={t('traceability.tiles.duration')}   value={formatDuration(totalMs)}                 color="var(--brand)" />
                  <MetricTile icon={<Activity size={18} />}     label={t('history.stats.tokens')}   value={totalTokens.toLocaleString('es-ES')}     color="var(--agent-write)" />
                  <MetricTile icon={<XCircle size={18} />}      label={t('traceability.tiles.errors')}          value={totalErrors}
                    color={totalErrors > 0 ? 'var(--error)' : 'var(--success)'} />
                  <MetricTile icon={<CheckCircle size={18} />}  label={t('traceability.tiles.completed')}  value={progressLabel}  color="var(--success)" />
                </div>

                <div className="trace-charts-grid">
                  <div className="trace-chart-card">
                    <div className="trace-chart-title"><Clock size={14} /> {t('traceability.latencyByAgent')}</div>
                    <BarChart data={latencyChart} unit="ms" />
                  </div>
                  <div className="trace-chart-card">
                    <div className="trace-chart-title"><Activity size={14} /> {t('history.tokensByAgent')}</div>
                    <BarChart data={tokensChart} unit="tokens" />
                  </div>
                </div>

                <div className="trace-section-title" style={{ marginBottom: 'var(--space-3)' }}>
                  {t('traceability.metricsByAgent')}
                </div>
                <table className="trace-log-table">
                  <thead>
                    <tr><th>{t('history.agent')}</th><th>{t('traceability.col.duration')}</th><th>{t('metrics.col.tokens')}</th><th>{t('metrics.col.state')}</th></tr>
                  </thead>
                  <tbody>
                    {metricsAgents.map(a => (
                      <tr key={a.name} className="trace-log-row">
                        <td>
                          <span style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                            {(() => { const m = agentMeta(a.name); const I = m?.icon; return I ? <I size={14} style={{ color: m.color }} /> : null; })()}
                            <span style={{ fontWeight: 500 }}>{a.label}</span>
                          </span>
                        </td>
                        <td style={{ fontFamily: 'var(--font-mono)', color: 'var(--text-secondary)' }}>
                          {formatDuration(a.latencyMs)}
                        </td>
                        <td style={{ fontFamily: 'var(--font-mono)', color: 'var(--text-secondary)' }}>
                          {a.tokens.toLocaleString('es-ES')}
                        </td>
                        <td>
                          <span className={`badge ${a.status === 'completed' ? 'badge-approved' : a.status === 'failed' || a.status === 'error' ? 'badge-error' : a.status === 'running' ? 'badge-running' : 'badge-pending'}`}>
                            {a.status === 'completed' ? t('traceability.status.completed') : a.status === 'abstained' ? t('traceability.status.abstained') : a.status === 'failed' ? t('traceability.status.failed') : a.status === 'running' ? t('traceability.status.running') : t('traceability.status.waiting')}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </>
            )}
          </div>

          {/* ══ TAB 4: INTEGRIDAD (T17.6 / AC6) ══ */}
          <div style={{ display: activeTab === 'integrity' ? undefined : 'none' }}>
            <div className="trace-section-header">
              <div>
                <div className="trace-section-title">{t('traceability.integrity.title')}</div>
                <div className="trace-section-sub">
                  {t('traceability.integrity.sub')}
                </div>
              </div>
              <div style={{ display: 'flex', gap: 6 }}>
                <button className="btn btn-ghost btn-sm" onClick={handleExport} disabled={exporting}
                  style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
                  <Download size={13} /> {exporting ? t('traceability.exporting') : t('history.exportJsonl')}
                </button>
                <button className="btn btn-secondary btn-sm" onClick={loadIntegrity}
                  disabled={integrityLoading}
                  style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
                  <Loader size={13} style={integrityLoading ? { animation: 'spin 1s linear infinite' } : undefined} />
                  {integrityLoading ? t('traceability.integrity.verifying') : t('traceability.integrity.verify')}
                </button>
              </div>
            </div>

            {integrityError && (
              <div className="trace-notice trace-notice-warning">
                <strong>{t('traceability.integrity.couldNotVerify')}</strong> {integrityError}
                <div style={{ marginTop: 4, fontSize: 'var(--font-size-xs)' }}>
                  {t('traceability.integrity.unknownNote')}
                </div>
              </div>
            )}

            {!integrity && !integrityLoading && !integrityError && (
              <EmptyState icon={<ShieldCheck size={28} />}
                title={t('traceability.integrity.unverifiedTitle')}
                description={t('traceability.integrity.unverifiedDescription')} />
            )}

            {integrity && !integrity.available && (
              <EmptyState icon={<ShieldAlert size={28} />}
                title={t('traceability.integrity.noTraceTitle')}
                description={t('traceability.integrity.noTraceDescription')} />
            )}

            {integrity?.available && (
              <>
                {(integrity.executions || []).map(ej => {
                  // Tres estados, no dos: una ejecución sin un solo hash no está
                  // rota, está sin comprobar. Pintarla de rojo sería alarmismo.
                  const rota    = ej.status === 'rota';
                  const sinCadena = ej.status === 'sin_cadena';
                  return (
                  <div key={ej.run_number}
                    className={`trace-notice ${rota ? 'trace-notice-warning' : 'trace-notice-info'}`}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 4 }}>
                      {rota
                        ? <ShieldAlert size={16} style={{ color: 'var(--status-warning)' }} />
                        : sinCadena
                          ? <Info size={16} style={{ color: 'var(--text-muted)' }} />
                          : <ShieldCheck size={16} style={{ color: 'var(--status-success)' }} />}
                      <strong>
                        {ej.runs_total > 1 ? t('traceability.integrity.passOf', { n: ej.run_number, total: ej.runs_total }) : t('history.execution')}
                        {' — '}
                        {rota ? t('traceability.integrity.broken') : sinCadena ? t('traceability.integrity.noChain') : t('traceability.integrity.intact')}
                      </strong>
                    </div>
                    <div style={{ fontSize: 'var(--font-size-xs)', color: 'var(--text-secondary)' }}>
                      {sinCadena ? (
                        <>
                          {t('traceability.integrity.beforeChain', { count: ej.steps })}
                        </>
                      ) : (
                        <>
                          {t('traceability.integrity.verifiedOf', { verified: ej.verified, count: ej.steps })}
                          {ej.unchained > 0 && (
                            <> · {t('traceability.integrity.unchained', { count: ej.unchained })}</>
                          )}
                        </>
                      )}
                    </div>
                    {(ej.issues || []).length > 0 && (
                      <ul style={{ margin: '8px 0 0 16px', padding: 0, fontSize: 'var(--font-size-xs)' }}>
                        {ej.issues.map((p, i) => (
                          <li key={i} style={{ marginBottom: 2 }}>
                            <strong>{t('traceability.integrity.step', { n: p.position })}</strong>
                            {p.agent_name ? ` (${agentLabel(p.agent_name)})` : ''}:{' '}
                            {p.problem === 'contenido_alterado' ? t('traceability.integrity.tampered') : t('traceability.integrity.brokenLink')}
                            {' — '}{p.detail}
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                  );
                })}

                {/* AC6: el alcance se dice en la interfaz, no solo en la documentación.
                    Viene del servidor para que no puedan divergir. */}
                <div className="trace-notice trace-notice-info" style={{ marginTop: 12 }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 6 }}>
                    <Info size={15} />
                    <strong>{t('traceability.integrity.scopeTitle')}</strong>
                  </div>
                  <div style={{ fontSize: 'var(--font-size-xs)', lineHeight: 1.7 }}>
                    <p style={{ margin: '0 0 6px' }}>
                      <strong style={{ color: 'var(--status-success)' }}>{t('traceability.integrity.guarantees')} </strong>
                      {integrity.scope?.guarantees}
                    </p>
                    <p style={{ margin: 0 }}>
                      <strong style={{ color: 'var(--status-warning)' }}>{t('traceability.integrity.doesNotGuarantee')} </strong>
                      {integrity.scope?.does_not_guarantee}
                    </p>
                  </div>
                </div>
              </>
            )}
          </div>

        </div>{/* /trace-left-panel */}

        {/* ─── PREVIEW DEL ARTÍCULO ─── */}
        <div className="trace-right-panel">
          <div className="trace-preview-header">
            <span style={{ fontWeight: 600, fontSize: 'var(--font-size-sm)' }}>
              {t('traceability.previewTitle')}
            </span>
            <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
              {hasFailedSteps && <span className="badge badge-rejected">{t('execution.preview.error')}</span>}
              {!hasFailedSteps && isGeneratingPreview && <span className="badge badge-running animate-pulse">{t('execution.preview.generating')}</span>}
              {!hasFailedSteps && done && !abstained && preview && <span className="badge badge-approved">{t('traceability.draftBadge')}</span>}
              {done && abstained && <span className="badge badge-draft">{t('execution.preview.stopped')}</span>}
            </div>
          </div>
          <div className="trace-preview-body">
            {preview ? (
              <div className="markdown-body"><ReactMarkdown>{preview}</ReactMarkdown></div>
            ) : (
              <EmptyState icon={<FileText size={28} />}
                title={t('execution.preview.waitingTitle')}
                description={t('execution.preview.waitingDescription')} />
            )}
          </div>
        </div>

      </div>{/* /trace-body */}
    </div>
  );
}
