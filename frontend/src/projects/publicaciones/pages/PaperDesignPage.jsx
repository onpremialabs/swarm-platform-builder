import React, { useCallback, useEffect, useRef, useState } from 'react';
import { LoadingState, ErrorState } from '../../../platform/components/ui/states';
import { useParams, useNavigate } from 'react-router-dom';
import { ArrowLeft, Save, Loader, Columns2, Square, ImagePlus, Download, Check, AlertCircle } from 'lucide-react';
import { articlesApi } from '../api/articles';
import toast from 'react-hot-toast';
import { PAPER_ACCENTS } from '../paperTheme';
import { tr, useT } from '../i18n/useT';

/**
 * Paper design studio: edit the text of the article and presentation with a live
 * preview of the final layout (SPEC-022 / T11.4).
 *
 * Two views, both rendered **server-side**: «PDF» is the document compiled
 * from LaTeX, the same file the download gives; «quick view» is the HTML layout,
 * which repaints faster while typing and is the fallback where there is no TeX
 * engine. The user never writes CSS — every control picks from a closed allowlist
 * that the backend validates again on save.
 */

// Mirrors the allowlists in backend/app/modules/agents/adapters/paper_layout.py.
// The backend is the source of truth: anything it does not recognise falls back
// to the format preset, so a drift here degrades gracefully instead of breaking.
const FONTS = [
  { value: 'times', label: 'Times New Roman', preview: "'Times New Roman', serif" },
  { value: 'georgia', label: 'Georgia', preview: 'Georgia, serif' },
  { value: 'palatino', label: 'Palatino', preview: "'Palatino Linotype', serif" },
  { value: 'helvetica', label: 'Helvetica', preview: 'Helvetica, Arial, sans-serif' },
  { value: 'arial', label: 'Arial', preview: 'Arial, sans-serif' },
  { value: 'verdana', label: 'Verdana', preview: 'Verdana, sans-serif' },
];

// Espejo de «_THEME_ACCENTS» del backend: son los colores del **paper**, no de la
// interfaz. Ver el porqué en src/paperTheme.js.
const ACCENTS = PAPER_ACCENTS;

const FORMATS = [
  { value: 'apa', label: 'paperDesign.format.apa' },
  { value: 'ieee', label: 'paperDesign.format.ieee' },
  { value: 'acl', label: 'paperDesign.format.acl' },
  { value: 'vancouver', label: 'paperDesign.format.vancouver' },
  { value: 'chicago', label: 'paperDesign.format.chicago' },
  { value: 'nature', label: 'paperDesign.format.nature' },
];

const PREVIEW_DEBOUNCE_MS = 400;   // AC3 requires the repaint within 1 s of the last change
const PDF_DEBOUNCE_MS = 1200;      // compiling takes a couple of seconds: wait for a real pause
const FONT_SAMPLE = 'Aa';

export default function PaperDesignPage() {
  const { t } = useT();
  const { id } = useParams();
  const navigate = useNavigate();

  const [draft, setDraft] = useState(null);      // {title, abstract, body, scientific_format, theme}
  const [html, setHtml] = useState('');
  const [loading, setLoading] = useState(true);
  const [rendering, setRendering] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [previewKey, setPreviewKey] = useState(0);
  const [view, setView] = useState('pdf');       // 'pdf' | 'quick'
  const [tab, setTab] = useState('design');      // 'design' | 'text'
  const [pdfUrl, setPdfUrl] = useState('');
  const [pdfError, setPdfError] = useState('');
  const [pdfDisabled, setPdfDisabled] = useState(false);
  const [compiling, setCompiling] = useState(false);
  const pdfSeq = useRef(0);

  // Guards against an out-of-order response overwriting a newer preview.
  const requestSeq = useRef(0);

  useEffect(() => {
    articlesApi.get(id)
      .then(a => {
        setDraft({
          title: a.title || '',
          abstract: a.abstract || '',
          body: a.body || '',
          scientific_format: (a.scientific_format && a.scientific_format !== 'none')
            ? a.scientific_format : 'apa',
          theme: a.theme || {},
        });
      })
      .catch(() => setError(true))
      .finally(() => setLoading(false));
  }, [id]);

  const renderPreview = useCallback(async (current) => {
    const seq = ++requestSeq.current;
    setRendering(true);
    try {
      const out = await articlesApi.previewPaper(id, current);
      if (seq === requestSeq.current) {   // ignore stale responses
        setHtml(out);
        setPreviewKey(k => k + 1);
      }
    } catch {
      if (seq === requestSeq.current) toast.error(tr('paperDesign.previewError'));
    } finally {
      if (seq === requestSeq.current) setRendering(false);
    }
  }, [id]);

  const compilePdf = useCallback(async (current) => {
    const seq = ++pdfSeq.current;
    setCompiling(true);
    try {
      const blob = await articlesApi.previewPdf(id, current);
      if (seq !== pdfSeq.current) return;
      setPdfUrl(URL.createObjectURL(blob));
      setPdfError('');
    } catch (err) {
      if (seq !== pdfSeq.current) return;
      // Con responseType 'blob' el cuerpo del error también llega como blob.
      let detail;
      try { detail = JSON.parse(await err.response.data.text()).detail; } catch { detail = null; }
      if (detail?.code === 'pdf_preview_disabled') {
        setPdfDisabled(true);
        setView('quick');
      } else {
        setPdfError(typeof detail === 'string' ? detail : tr('paperDesign.pdfError'));
      }
    } finally {
      if (seq === pdfSeq.current) setCompiling(false);
    }
  }, [id]);

  // Cada PDF nuevo libera el anterior (y el último, al salir).
  useEffect(() => () => { if (pdfUrl) URL.revokeObjectURL(pdfUrl); }, [pdfUrl]);

  // Debounced repaint: one request after the user stops typing / clicking.
  useEffect(() => {
    if (!draft) return undefined;
    const timer = view === 'pdf'
      ? setTimeout(() => compilePdf(draft), PDF_DEBOUNCE_MS)
      : setTimeout(() => renderPreview(draft), PREVIEW_DEBOUNCE_MS);
    return () => clearTimeout(timer);
  }, [draft, view, renderPreview, compilePdf]);

  const update = (patch) => {
    setDraft(d => ({ ...d, ...patch }));
    setDirty(true);
  };
  const updateTheme = (patch) => {
    setDraft(d => ({ ...d, theme: { ...d.theme, ...patch } }));
    setDirty(true);
  };

  const handleInsertImage = async (file) => {
    if (!file) return;
    try {
      const asset = await articlesApi.uploadAsset(id, file);
      // Append the reference at the end of the body; the preview picks it up on
      // the next debounce tick, so the figure shows up without a manual step.
      update({ body: `${draft.body}\n\n${asset.markdown}\n` });
      toast.success(tr('paperDesign.figureInserted'));
    } catch (e) {
      const detail = e?.response?.data?.detail;
      toast.error(detail || tr('paperDesign.figureError'));
    }
  };

  // «Volver» va a un destino explícito y no a «navigate(-1)» (BUG-005): la vista
  // previa es un iframe que se repinta con cada edición, y cada repintado puede
  // dejar una entrada en el historial de sesión. «-1» se comía esa entrada en el
  // primer clic y solo el segundo salía de la página.
  const handleBack = () => {
    if (dirty && !globalThis.confirm(t('paperDesign.unsavedConfirm'))) return;
    navigate(`/dashboard/articles/${id}`);
  };

  const handleSave = async () => {
    setSaving(true);
    try {
      await articlesApi.update(id, {
        title: draft.title,
        abstract: draft.abstract,
        body: draft.body,
        scientific_format: draft.scientific_format,
        theme: draft.theme,
      });
      setDirty(false);
      toast.success(tr('paperDesign.saved'));
    } catch {
      toast.error(tr('paperDesign.saveError'));
    } finally {
      setSaving(false);
    }
  };

  if (loading) {
    return <div className="page-body"><LoadingState label={t('paperDesign.loading')} /></div>;
  }

  if (error || !draft) {
    return (
      <div className="page-body">
        <ErrorState
          title={t('paperDesign.loadErrorTitle')}
          description={t('paperDesign.loadErrorDescription')}
          onRetry={() => globalThis.location.reload()}
          retryLabel={t('paperDesign.retry')}
        />
      </div>
    );
  }

  const columns = draft.theme.columns;
  const busy = view === 'pdf' ? compiling : rendering;
  const fontOptions = [{ value: '', label: t('paperDesign.formatDefault'), preview: 'inherit' }, ...FONTS];
  const columnOptions = [
    { value: 1, label: t('paperDesign.columnsOne'), icon: Square },
    { value: 2, label: t('paperDesign.columnsTwo'), icon: Columns2 },
    { value: undefined, label: t('paperDesign.columnsAuto') },
  ];

  return (
    <div className="studio">
      {/* Header */}
      <div className="studio-header">
        <button className="btn btn-ghost btn-sm" onClick={handleBack} aria-label={t('common.back')}>
          <ArrowLeft size={15} /> {t('common.back')}
        </button>
        <strong style={{ flex: 1 }}>{t('paperDesign.title')}</strong>
        {busy && (
          <span className="studio-status" role="status">
            <Loader size={12} style={{ animation: 'spin 1s linear infinite' }} />
            {view === 'pdf' ? t('paperDesign.compiling') : t('paperDesign.updatingPreview')}
          </span>
        )}
        <div className="tabs" role="group" aria-label={t('paperDesign.viewAria')}>
          <button className={`tab ${view === 'pdf' ? 'active' : ''}`} aria-pressed={view === 'pdf'}
            onClick={() => setView('pdf')} disabled={pdfDisabled}>
            {t('paperDesign.viewPdf')}
          </button>
          <button className={`tab ${view === 'quick' ? 'active' : ''}`} aria-pressed={view === 'quick'}
            onClick={() => setView('quick')}>
            {t('paperDesign.viewQuick')}
          </button>
        </div>
        {view === 'pdf' && pdfUrl && (
          <a className="btn btn-ghost btn-sm" href={pdfUrl} download="paper.pdf">
            <Download size={15} /> {t('paperDesign.download')}
          </a>
        )}
        <button className="btn btn-primary btn-sm" onClick={handleSave} disabled={saving || !dirty}>
          <Save size={15} /> {saving ? t('paperDesign.saving') : dirty ? t('paperDesign.save') : t('paperDesign.savedState')}
        </button>
      </div>

      <div style={{ display: 'flex', flex: 1, minHeight: 0 }}>
        {/* ── Controls + text ─────────────────────────────────────────── */}
        <div className="studio-panel">
          <div className="tabs studio-tabs" role="group" aria-label={t('paperDesign.tabsAria')}>
            <button className={`tab ${tab === 'design' ? 'active' : ''}`} aria-pressed={tab === 'design'}
              onClick={() => setTab('design')}>
              {t('paperDesign.tabDesign')}
            </button>
            <button className={`tab ${tab === 'text' ? 'active' : ''}`} aria-pressed={tab === 'text'}
              onClick={() => setTab('text')}>
              {t('paperDesign.tabText')}
            </button>
          </div>

          {tab === 'design' && (
            <>
              <section className="studio-card">
                <h4 className="studio-label">{t('paperDesign.citationFormat')}</h4>
                <select
                  className="input" style={{ width: '100%' }}
                  value={draft.scientific_format}
                  onChange={e => update({ scientific_format: e.target.value })}
                  aria-label={t('paperDesign.citationFormat')}
                >
                  {FORMATS.map(f => <option key={f.value} value={f.value}>{t(f.label)}</option>)}
                </select>
              </section>

              <section className="studio-card">
                <h4 className="studio-label">{t('paperDesign.typography')}</h4>
                <div className="studio-fonts">
                  {fontOptions.map(f => {
                    const active = (draft.theme.font || '') === f.value;
                    return (
                      <button key={f.value || 'default'} className="studio-choice" aria-pressed={active}
                        onClick={() => updateTheme({ font: f.value || undefined })}>
                        <span className="studio-sample" style={{ fontFamily: f.preview }} aria-hidden="true">{FONT_SAMPLE}</span>
                        <span>{f.label}</span>
                      </button>
                    );
                  })}
                </div>
              </section>

              <section className="studio-card">
                <h4 className="studio-label">{t('paperDesign.accentColor')}</h4>
                <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                  {ACCENTS.map(a => {
                    const active = (draft.theme.accent_color || 'ink') === a.value;
                    return (
                      <button
                        key={a.value}
                        className="studio-swatch"
                        onClick={() => updateTheme({ accent_color: a.value })}
                        title={t(`paperDesign.accent.${a.value}`)}
                        aria-label={t('paperDesign.accentAria', { name: t(`paperDesign.accent.${a.value}`) })}
                        aria-pressed={active}
                        style={{ background: a.hex }}
                      >
                        {active && <Check size={15} aria-hidden="true" />}
                      </button>
                    );
                  })}
                </div>
              </section>

              <section className="studio-card">
                <h4 className="studio-label">{t('paperDesign.columns')}</h4>
                <div className="studio-columns">
                  {columnOptions.map(({ value, label, icon: Icon }) => (
                    <button key={label} className="studio-choice" aria-pressed={columns === value}
                      onClick={() => updateTheme({ columns: value })}>
                      {Icon && <Icon size={14} aria-hidden="true" />} {label}
                    </button>
                  ))}
                </div>
                <p className="studio-hint">{t('paperDesign.columnsAutoHint')}</p>
              </section>

              <section className="studio-card">
                <h4 className="studio-label">{t('paperDesign.figures')}</h4>
                <label className="studio-upload">
                  <ImagePlus size={16} /> {t('paperDesign.insertImage')}
                  <input
                    type="file"
                    accept=".png,.jpg,.jpeg,.gif,.webp"
                    style={{ display: 'none' }}
                    onChange={e => { handleInsertImage(e.target.files?.[0]); e.target.value = ''; }}
                    aria-label={t('paperDesign.insertImageAria')}
                  />
                </label>
                <p className="studio-hint">
                  {t('paperDesign.figuresHintBefore')}
                  {' '}<code>![pie](asset:…)</code>{t('paperDesign.figuresHintAfter')}
                </p>
              </section>
            </>
          )}

          {tab === 'text' && (
            <section className="studio-card studio-text">
              <label className="studio-label" htmlFor="studio-title">{t('paperDesign.fieldTitle')}</label>
              <input
                id="studio-title" className="input"
                value={draft.title} onChange={e => update({ title: e.target.value })}
                aria-label={t('paperDesign.titleAria')}
              />
              <label className="studio-label" htmlFor="studio-abstract">{t('paperDesign.abstract')}</label>
              <textarea
                id="studio-abstract" className="input" rows={5}
                value={draft.abstract} onChange={e => update({ abstract: e.target.value })}
                aria-label={t('paperDesign.abstract')}
              />
              <label className="studio-label" htmlFor="studio-body">{t('paperDesign.body')}</label>
              <textarea
                id="studio-body" className="input studio-body"
                value={draft.body} onChange={e => update({ body: e.target.value })}
                aria-label={t('paperDesign.bodyAria')}
              />
            </section>
          )}
        </div>

        {/* ── Live preview ────────────────────────────────────────────── */}
        <div style={{ flex: 1, minWidth: 0, background: 'var(--bg-canvas)', display: 'flex', flexDirection: 'column' }}>
          {pdfDisabled && <p className="studio-notice" role="status">{t('paperDesign.pdfDisabled')}</p>}
          {view === 'pdf' ? (
            <>
              {pdfError && (
                <p className="studio-notice" role="alert"><AlertCircle size={14} aria-hidden="true" /> {pdfError}</p>
              )}
              {pdfUrl ? (
                // Un iframe nuevo por PDF, igual que la vista rápida (BUG-005). Sin «sandbox»:
                // el visor de PDF del navegador no funciona dentro de uno, y el blob es nuestro.
                <iframe key={pdfUrl} title={t('paperDesign.pdfTitle')} src={`${pdfUrl}#view=FitH&navpanes=0`}
                  style={{ width: '100%', flex: 1, border: 'none' }} />
              ) : !pdfError && <LoadingState label={t('paperDesign.compiling')} />}
            </>
          ) : (
            <iframe
              // Cada previa es un iframe nuevo: la primera navegación de un iframe
              // recién creado sustituye a about:blank y no añade entrada al historial,
              // mientras que cambiar «srcdoc» de uno ya cargado sí la añade (BUG-005).
              key={previewKey}
              title={t('paperDesign.previewTitle')}
              srcDoc={html}
              // Static HTML+CSS only: no scripts, no same-origin (T2.2).
              sandbox=""
              style={{ width: '100%', flex: 1, border: 'none', background: 'var(--paper-surface)' }}
            />
          )}
        </div>
      </div>
    </div>
  );
}
