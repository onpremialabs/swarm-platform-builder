import React, { useCallback, useEffect, useId, useRef, useState } from 'react';
import { ChevronDown, Download, ExternalLink, X } from 'lucide-react';
import toast from 'react-hot-toast';
import { ErrorState, LoadingState } from '../../../platform/components/ui/states';
import { articlesApi } from '../api/articles';
import {
  buildActions, classifyDownloadError, defaultTemplateId, downloadParams, hasTemplateChoice,
  isEmptyExports, officialTemplates, resolveTemplateId, selectableTemplates,
} from '../exportMenu';
import { useT } from '../i18n/useT';

// Por qué solo hay borrador (SPEC-039 / AC4): los motivos vienen del servidor como códigos.
const REASON_KEYS = {
  not_approved: 'detail.exportReasonNotApproved',
  no_gate_report: 'detail.exportReasonNoGateReport',
  gate_stale: 'detail.exportReasonGateStale',
  gate_blockers: 'detail.exportReasonGateBlockers',
};

const EMPTY = { formats: [], figures: 0, mode: 'final', reasons: [], templates: [], official_templates: [] };

/**
 * Menú «Exportar» del detalle del artículo (SPEC-039 / T27.7). Sustituye a la tarjeta «Descargas»
 * de SPEC-044: un solo sitio para LaTeX (.zip/.tex/.bib), CSL JSON, PDF y .docx, con selector de
 * plantilla. Qué ofrecer y con qué parámetros lo decide `exportMenu.js` (puro, con tests); aquí solo
 * se pinta. Patrón de disclosure: el botón abre un panel no modal; Esc y clic fuera lo cierran y el
 * foco vuelve al botón.
 *
 * `status` es el estado del artículo: el modo borrador/final depende de él, así que al cambiar
 * (aprobar, publicar) se vuelve a preguntar a `/exports`.
 */
export default function ExportMenu({ articleId, status }) {
  const { t } = useT();
  const [info, setInfo] = useState(EMPTY);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const [open, setOpen] = useState(false);
  const [templateId, setTemplateId] = useState(null);
  const [downloading, setDownloading] = useState(null);
  const [notices, setNotices] = useState([]);
  const rootRef = useRef(null);
  const triggerRef = useRef(null);
  const panelRef = useRef(null);
  const panelId = useId();

  const load = useCallback(() => {
    setLoading(true);
    setError(false);
    return articlesApi.exports(articleId)
      .then((d) => {
        const next = { ...EMPTY, ...d, formats: d.formats || [], reasons: d.reasons || [] };
        setInfo(next);
        setTemplateId((current) => resolveTemplateId(next, current));
      })
      .catch(() => { setError(true); setInfo(EMPTY); })
      .finally(() => setLoading(false));
  }, [articleId]);

  useEffect(() => { load(); }, [load, status]);

  const close = useCallback((restoreFocus = false) => {
    setOpen(false);
    if (restoreFocus) triggerRef.current?.focus();
  }, []);

  // Clic fuera cierra (sin robar el foco: la persona ya eligió dónde ir).
  useEffect(() => {
    if (!open) return undefined;
    const onDown = (e) => { if (rootRef.current && !rootRef.current.contains(e.target)) close(false); };
    document.addEventListener('mousedown', onDown);
    return () => document.removeEventListener('mousedown', onDown);
  }, [open, close]);

  // Al abrir, el foco pasa al primer control del panel.
  useEffect(() => {
    if (!open) return;
    panelRef.current?.querySelector('select, button:not(:disabled)')?.focus();
  }, [open]);

  const onKeyDown = (e) => {
    if (e.key === 'Escape' && open) {
      e.stopPropagation();
      close(true);
      return;
    }
    if (!open || (e.key !== 'ArrowDown' && e.key !== 'ArrowUp')) return;
    const items = Array.from(panelRef.current?.querySelectorAll('select, button[data-export-item]:not(:disabled)') || []);
    if (!items.length) return;
    e.preventDefault();
    const at = items.indexOf(document.activeElement);
    const next = e.key === 'ArrowDown' ? (at + 1) % items.length : (at - 1 + items.length) % items.length;
    items[next].focus();
  };

  // Si el foco sale del menú con Tab, se cierra: no queda un panel abierto fuera de la secuencia.
  const onBlur = (e) => {
    if (open && e.relatedTarget && rootRef.current && !rootRef.current.contains(e.relatedTarget)) setOpen(false);
  };

  const handleDownload = async (kind) => {
    setDownloading(kind);
    setNotices([]);
    try {
      const avisos = await articlesApi.downloadExport(articleId, kind, downloadParams(info, kind, templateId));
      setNotices(avisos);
      close(true);
    } catch (err) {
      const fallo = classifyDownloadError(err);
      const msg = t(fallo.key);
      toast.error(fallo.serverDetail ? `${msg} ${fallo.serverDetail}` : msg);
      // 409/422 de plantilla: lo que se creía del modo o del catálogo ya no vale.
      if (fallo.reload) load();
    } finally {
      setDownloading(null);
    }
  };

  const templates = selectableTemplates(info);
  const officials = officialTemplates(info);
  const actions = buildActions(info, templateId);
  const draft = info.mode === 'draft';
  const empty = !loading && !error && isEmptyExports(info);
  const hasLatex = info.formats.includes('tex') || info.formats.includes('bib');

  return (
    <div className="card" ref={rootRef} onKeyDown={onKeyDown} onBlur={onBlur}>
      {loading && <LoadingState label={t('detail.exportsLoading')} />}
      {!loading && error && (
        <ErrorState description={t('detail.exportsLoadError')} onRetry={load} retryLabel={t('detail.exportsRetry')} />
      )}
      {!loading && !error && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-2)' }}>
          <div style={{ position: 'relative' }}>
            <button
              ref={triggerRef}
              type="button"
              className="btn btn-ghost btn-sm w-full"
              style={{ justifyContent: 'space-between' }}
              aria-haspopup="true"
              aria-expanded={open}
              aria-controls={open ? panelId : undefined}
              aria-describedby={empty ? `${panelId}-empty` : undefined}
              aria-label={t('detail.exportMenuAria')}
              disabled={empty}
              onClick={() => setOpen((v) => !v)}
            >
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 'var(--space-2)' }}>
                <Download size={13} /> {t('detail.exportMenu')}
              </span>
              <ChevronDown size={13} />
            </button>

            {open && (
              <div
                id={panelId}
                ref={panelRef}
                role="group"
                aria-label={t('detail.exportMenuAria')}
                style={{
                  position: 'absolute', top: 'calc(100% + var(--space-2))', left: 0, right: 0, zIndex: 50,
                  background: 'var(--bg-surface)', border: '1px solid var(--border-default)',
                  borderRadius: 'var(--radius-lg)', boxShadow: 'var(--shadow-3)', padding: 'var(--space-3)',
                  display: 'flex', flexDirection: 'column', gap: 'var(--space-2)',
                }}
              >
                {draft && (
                  <div role="note" style={{ fontSize: 'var(--font-size-xs)', color: 'var(--status-warning)' }}>
                    {t('detail.exportDraftNotice', {
                      reasons: (info.reasons.length ? info.reasons : ['unknown'])
                        .map((r) => t(REASON_KEYS[r] || 'detail.exportReasonUnknown')).join('; '),
                    })}
                  </div>
                )}

                {hasTemplateChoice(info) && (
                  <div className="input-group">
                    <label className="input-label" htmlFor={`${panelId}-template`}>{t('detail.exportTemplateLabel')}</label>
                    <select
                      id={`${panelId}-template`}
                      className="input"
                      value={templateId ?? ''}
                      onChange={(e) => setTemplateId(e.target.value)}
                      disabled={downloading !== null}
                    >
                      {templates.map((tpl) => {
                        const name = tpl.name || tpl.id;
                        const base = tpl.license ? t('detail.exportTemplateOption', { name, license: tpl.license }) : name;
                        return (
                          <option key={tpl.id} value={tpl.id}>
                            {tpl.id === defaultTemplateId(info) ? [base, t('detail.exportTemplateDefault')].join(' ') : base}
                          </option>
                        );
                      })}
                    </select>
                  </div>
                )}

                {actions.map((a) => {
                  const busy = downloading === a.kind;
                  const format = t(`detail.exportFormat.${a.kind}`);
                  const label = busy && a.kind === 'pdf'
                    ? t('detail.downloadPdfBusy')
                    : t(a.draft ? 'detail.exportActionDraft' : 'detail.exportAction', { format });
                  return (
                    <button
                      key={a.kind}
                      type="button"
                      data-export-item
                      className="btn btn-ghost btn-sm w-full"
                      style={{ justifyContent: 'flex-start', flexDirection: 'column', alignItems: 'flex-start', gap: 0 }}
                      onClick={() => handleDownload(a.kind)}
                      disabled={downloading !== null || a.blocked}
                      aria-busy={busy}
                      aria-describedby={`${panelId}-hint-${a.kind}`}
                    >
                      <span>{label}</span>
                      <span id={`${panelId}-hint-${a.kind}`} style={{ fontSize: 'var(--font-size-xs)', color: 'var(--text-muted)' }}>
                        {a.blocked ? t('detail.exportTemplateUnsupported') : t(`detail.exportFormatHint.${a.kind}`)}
                      </span>
                    </button>
                  );
                })}

                {info.pdf?.available === false && (
                  <div role="note" style={{ fontSize: 'var(--font-size-xs)', color: 'var(--text-muted)' }}>{t('detail.exportPdfUnavailable')}</div>
                )}
                {hasLatex && (
                  <div style={{ fontSize: 'var(--font-size-xs)', color: 'var(--text-muted)' }}>{draft ? t('detail.exportBibNoteDraft') : t('detail.exportBibNote')}</div>
                )}
                {info.figures > 0 && info.formats.includes('tex') && (
                  <div role="note" style={{ fontSize: 'var(--font-size-xs)', color: 'var(--status-warning)' }}>
                    {t('detail.exportFiguresNote', { n: info.figures })}
                  </div>
                )}

                {officials.length > 0 && (
                  <div style={{ borderTop: '1px solid var(--border-subtle)', paddingTop: 'var(--space-2)' }}>
                    <div style={{ fontSize: 'var(--font-size-xs)', color: 'var(--text-muted)', marginBottom: 'var(--space-1)' }}>
                      {t('detail.exportOfficialHeading')}
                    </div>
                    <ul style={{ listStyle: 'none', margin: 0, padding: 0, display: 'flex', flexDirection: 'column', gap: 'var(--space-1)' }}>
                      {officials.map((o) => (
                        <li key={o.id} style={{ fontSize: 'var(--font-size-xs)' }}>
                          <a href={o.url} target="_blank" rel="noopener noreferrer"
                            style={{ display: 'inline-flex', alignItems: 'center', gap: 'var(--space-1)' }}>
                            {t('detail.exportOfficialLink', { name: o.name || o.id })} <ExternalLink size={11} aria-hidden="true" />
                          </a>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            )}
          </div>

          {empty && (
            <div id={`${panelId}-empty`} role="note" style={{ fontSize: 'var(--font-size-xs)', color: 'var(--text-muted)' }}>
              {t('detail.exportEmpty')}
            </div>
          )}

          {notices.length > 0 && (
            <div role="status" style={{ display: 'flex', gap: 'var(--space-2)', alignItems: 'flex-start', fontSize: 'var(--font-size-xs)', color: 'var(--status-warning)' }}>
              <div style={{ flex: 1 }}>
                {notices.map((n) => <div key={n.key}>{t(n.key, { n: n.n })}</div>)}
              </div>
              <button type="button" className="btn btn-ghost btn-sm btn-icon" onClick={() => setNotices([])} aria-label={t('detail.exportNoticeDismiss')}>
                <X size={12} />
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
