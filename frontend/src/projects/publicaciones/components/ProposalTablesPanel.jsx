import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { AlertTriangle, Check, Plus, RotateCcw, Trash2, X } from 'lucide-react';
import toast from 'react-hot-toast';
import { flowsApi } from '../../../platform/api/flows';
import { ErrorState, LoadingState } from '../../../platform/components/ui/states';
import { articlesApi } from '../api/articles';
import { useT } from '../i18n/useT';
import {
  addColumn, addRow, apiCode, changes, measurementsSection, removeColumn, removeRow, sectionExists,
  sectionTitle, setCell, shownSection, squareGrid, tableState, unconfirmedIds,
} from '../proposalTables';

const KNOWN = ['table_unreadable', 'table_ragged_rows', 'table_empty', 'table_cell_too_long', 'table_too_large',
  'table_invalid', 'table_not_found'];

const BADGE = { confirmed: 'badge-approved', pending: 'badge-pending', unreadable: 'badge-error', discarded: 'badge-draft' };

// Una tabla de la propuesta: se ve, se corrige, se ubica y se confirma o se descarta (SPEC-046/AC16).
function TableReview({ table, sections, locale, busy, disabled, onSave }) {
  const { t } = useT();
  // Una tabla que no se leyó bien puede traer filas desiguales: se completa con celdas vacías para
  // poder corregirla celda a celda (el servidor no la acepta hasta que la cuadrícula es rectangular).
  const initial = (tb) => (tb.readable ? tb : squareGrid(tb));
  const [draft, setDraft] = useState(() => initial(table));
  useEffect(() => { setDraft(initial(table)); }, [table]); // eslint-disable-line react-hooks/exhaustive-deps

  const state = tableState(table);
  const dirty = changes(table, draft);
  const destination = measurementsSection(sections);
  const goesToMeasurements = Boolean(draft.measurements && destination);
  const shown = draft.section ?? (table.section == null ? shownSection(table) : '');
  const frozen = disabled || busy || state === 'discarded';

  const grid = { header: draft.header, rows: draft.rows };
  const edit = (next) => setDraft((d) => ({ ...d, ...next }));
  // La sección sugerida por el encabezado solo vale cuando se guarda: hasta entonces no está elegida.
  const suggestionUnsaved = !goesToMeasurements && table.section == null && draft.section == null && Boolean(shown);
  const withSuggestion = () => ({ ...dirty, ...(suggestionUnsaved ? { section: shown } : {}) });
  const canSave = Boolean(dirty) || suggestionUnsaved;

  const page = table.page ? t('proposalTables.page', { page: table.page }) : '';
  const size = t('proposalTables.size', { count: table.rows.length, cols: table.header.length });

  const notes = [];
  if (state === 'unreadable') notes.push(t(`proposalTables.problems.${table.problem || 'unsupported_latex'}`));
  if (state === 'pending' && table.readable) notes.push(t('proposalTables.notUsedUntilConfirmed'));
  if (state !== 'discarded' && !goesToMeasurements) {
    if (!shown) notes.push(t('proposalTables.noSection'));
    else if (suggestionUnsaved) notes.push(t('proposalTables.suggestionUnsaved'));
    else if (!sectionExists(sections, shown)) notes.push(t('proposalTables.unknownSection'));
  }

  return (
    <details className="proposal-table" open={state === 'unreadable' || state === 'pending'}>
      <summary className="proposal-table-summary">
        <span className={`badge ${BADGE[state]}`}>{t(`proposalTables.state.${state}`)}</span>
        <span className="proposal-table-name">
          {table.caption || t('proposalTables.untitled', { number: table.id.replace(/^t/, '') })}
        </span>
        <span className="proposal-table-meta">
          {[t(`proposalTables.source.${table.source}`), page, size].filter(Boolean).join(' · ')}
        </span>
      </summary>

      <div className="proposal-table-body">
        {table.heading && (
          <div className="proposal-table-hint">{t('proposalTables.foundUnder', { heading: table.heading })}</div>
        )}
        {notes.map((n) => (
          <div key={n} className="proposal-table-note" role="note">
            <AlertTriangle size={14} aria-hidden="true" /> {n}
          </div>
        ))}
        {state === 'unreadable' && table.raw && (
          <details className="proposal-table-raw">
            <summary>{t('proposalTables.original')}</summary>
            <pre>{table.raw}</pre>
          </details>
        )}

        <div className="input-group">
          <label className="input-label" htmlFor={`cap-${table.id}`}>{t('proposalTables.caption')}</label>
          <input id={`cap-${table.id}`} className="input" value={draft.caption || ''} disabled={frozen}
            maxLength={300} onChange={(e) => edit({ caption: e.target.value })} />
        </div>

        <div className="proposal-grid-wrap">
          <table className="proposal-grid">
            <caption className="sr-only">{table.caption || t('proposalTables.untitled', { number: table.id.replace(/^t/, '') })}</caption>
            <thead>
              <tr>
                {draft.header.map((cell, c) => (
                  <th key={c} scope="col">
                    <input className="input" value={cell} disabled={frozen}
                      aria-label={t('proposalTables.headerCell', { col: c + 1 })}
                      onChange={(e) => edit(setCell(grid, -1, c, e.target.value))} />
                    {!frozen && draft.header.length > 1 && (
                      <button type="button" className="btn btn-ghost btn-sm" onClick={() => edit(removeColumn(grid, c))}
                        aria-label={t('proposalTables.removeColumn', { col: c + 1 })}><X size={12} aria-hidden="true" /></button>
                    )}
                  </th>
                ))}
                <th aria-hidden="true" />
              </tr>
            </thead>
            <tbody>
              {draft.rows.map((row, r) => (
                <tr key={r}>
                  {row.map((cell, c) => (
                    <td key={c}>
                      <input className="input" value={cell} disabled={frozen}
                        aria-label={t('proposalTables.cell', { row: r + 1, col: c + 1 })}
                        onChange={(e) => edit(setCell(grid, r, c, e.target.value))} />
                    </td>
                  ))}
                  <td>
                    {!frozen && (
                      <button type="button" className="btn btn-ghost btn-sm" onClick={() => edit(removeRow(grid, r))}
                        aria-label={t('proposalTables.removeRow', { row: r + 1 })}><X size={12} aria-hidden="true" /></button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {!frozen && (
          <div className="proposal-table-actions">
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => edit(addRow(grid))}>
              <Plus size={12} aria-hidden="true" /> {t('proposalTables.addRow')}
            </button>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => edit(addColumn(grid))}>
              <Plus size={12} aria-hidden="true" /> {t('proposalTables.addColumn')}
            </button>
          </div>
        )}

        <div className="proposal-table-place">
          <div className="input-group">
            <label className="input-label" htmlFor={`sec-${table.id}`}>{t('proposalTables.section')}</label>
            <select id={`sec-${table.id}`} className="input" value={goesToMeasurements ? '' : shown}
              disabled={frozen || goesToMeasurements}
              onChange={(e) => edit({ section: e.target.value || null })}>
              <option value="">{t('proposalTables.chooseSection')}</option>
              {!sectionExists(sections, shown) && <option value={shown}>{shown}</option>}
              {sections.map((s) => <option key={s.id} value={s.id}>{sectionTitle(s, locale)}</option>)}
            </select>
          </div>
          <label className="proposal-table-check">
            <input type="checkbox" checked={Boolean(draft.measurements)} disabled={frozen}
              onChange={(e) => edit({ measurements: e.target.checked })} />
            <span>
              {t('proposalTables.measurements')}
              <span className="proposal-table-hint">
                {destination
                  ? t('proposalTables.measurementsGoesTo', { section: sectionTitle(destination, locale) })
                  : t('proposalTables.measurementsNoSection')}
              </span>
            </span>
          </label>
        </div>

        <div className="proposal-table-actions">
          {state === 'discarded' ? (
            <button type="button" className="btn btn-secondary btn-sm" disabled={disabled || busy}
              onClick={() => onSave(table, { status: 'pending' })}>
              <RotateCcw size={12} aria-hidden="true" /> {t('proposalTables.restore')}
            </button>
          ) : (
            <>
              {state === 'unreadable' ? (
                // Una tabla que no se leyó no se confirma de un golpe: primero se guarda la
                // corrección (queda legible y sin confirmar) y después se confirma.
                <button type="button" className="btn btn-primary btn-sm" disabled={frozen}
                  onClick={() => onSave(table, { ...withSuggestion(), header: draft.header, rows: draft.rows })}>
                  <Check size={12} aria-hidden="true" /> {t('proposalTables.saveCorrection')}
                </button>
              ) : (
                <>
                  <button type="button" className="btn btn-primary btn-sm" disabled={frozen || (state === 'confirmed' && !canSave)}
                    onClick={() => onSave(table, { ...withSuggestion(), status: 'confirmed' })}>
                    <Check size={12} aria-hidden="true" /> {t(state === 'confirmed' ? 'proposalTables.saveConfirmed' : 'proposalTables.confirm')}
                  </button>
                  {state !== 'confirmed' && (
                    <button type="button" className="btn btn-secondary btn-sm" disabled={frozen || !canSave}
                      onClick={() => onSave(table, withSuggestion())}>
                      {t('proposalTables.save')}
                    </button>
                  )}
                </>
              )}
              <button type="button" className="btn btn-ghost btn-sm" disabled={frozen}
                onClick={() => onSave(table, { status: 'discarded' })}>
                <Trash2 size={12} aria-hidden="true" /> {t('proposalTables.discard')}
              </button>
            </>
          )}
        </div>
      </div>
    </details>
  );
}

// Tablas extraídas de la propuesta (SPEC-046/AC16, AC22): se revisan antes de ejecutar y la revisión
// se guarda con el artículo, así que se puede dejar a medias y retomar.
export default function ProposalTablesPanel({ articleId, refreshKey, disabled = false }) {
  const { t, locale } = useT();
  const [data, setData] = useState(null);
  const [error, setError] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [catalog, setCatalog] = useState(null);
  const [typeId, setTypeId] = useState(null);

  const load = useCallback((forType) => {
    setLoading(true);
    setError(false);
    articlesApi.getProposalTables(articleId, forType)
      // Las tablas que no cambiaron conservan su objeto: así guardar una no borra lo que se está
      // escribiendo en otra.
      .then((d) => setData((prev) => (prev ? {
        ...d,
        tables: d.tables.map((n) => {
          const old = prev.tables.find((o) => o.id === n.id);
          return old && JSON.stringify(old) === JSON.stringify(n) ? old : n;
        }),
      } : d)))
      .catch(() => setError(true))
      .finally(() => setLoading(false));
  }, [articleId]);

  useEffect(() => { load(typeId); }, [load, refreshKey]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    flowsApi.paperTypes().then(setCatalog).catch(() => setCatalog(null));
  }, []);

  const types = catalog?.types || [];
  const current = typeId ?? data?.paper_type ?? catalog?.default ?? '';
  const sections = data?.sections || [];

  const review = async (table, patch) => {
    setBusy(true);
    try {
      await articlesApi.reviewProposalTable(articleId, table.id, patch);
      load(typeId);
    } catch (err) {
      const code = apiCode(err);
      toast.error(t(KNOWN.includes(code) ? `proposalTables.errors.${code}` : 'proposalTables.errors.fallback'));
    } finally {
      setBusy(false);
    }
  };

  const discardPending = async () => {
    const ids = unconfirmedIds(data.tables);
    if (!ids.length || !window.confirm(t('proposalTables.confirmDiscardPending', { count: ids.length }))) return;
    setBusy(true);
    try {
      await articlesApi.discardProposalTables(articleId, ids);
      load(typeId);
    } catch {
      toast.error(t('proposalTables.errors.fallback'));
    } finally {
      setBusy(false);
    }
  };

  const summary = useMemo(() => data?.counts || { active: 0, cells: 0, pending: 0, unreadable: 0 }, [data]);

  if (loading && !data) return <LoadingState compact label={t('proposalTables.loading')} />;
  if (error && !data) {
    return <ErrorState title={t('proposalTables.loadError')} onRetry={() => load(typeId)} />;
  }
  if (!data || data.tables.length === 0) {
    return <div className="proposal-table-hint">{t('proposalTables.none')}</div>;
  }

  return (
    <section className="proposal-tables" aria-labelledby={`pt-${articleId}`}>
      <div id={`pt-${articleId}`} className="proposal-tables-title">{t('proposalTables.title')}</div>
      <div className="proposal-table-hint">{t('proposalTables.help')}</div>
      <div className="proposal-tables-summary" aria-live="polite">
        {t('proposalTables.summary', { active: summary.active, cells: summary.cells, pending: summary.pending })}
      </div>

      {data.problem && (
        <div className="proposal-table-note proposal-table-note-error" role="alert">
          <AlertTriangle size={14} aria-hidden="true" />
          {' '}{t(`proposalTables.problem.${data.problem}`, {
            active: summary.active, cells: summary.cells,
            maxTables: data.limits.max_tables, maxCells: data.limits.max_cells,
          })}
          {unconfirmedIds(data.tables).length > 0 && (
            <button type="button" className="btn btn-secondary btn-sm" disabled={disabled || busy} onClick={discardPending}>
              {t('proposalTables.discardPending')}
            </button>
          )}
        </div>
      )}

      {types.length > 1 && (
        <div className="input-group">
          <label className="input-label" htmlFor={`type-${articleId}`}>{t('proposalTables.forType')}</label>
          <select id={`type-${articleId}`} className="input" value={current}
            onChange={(e) => { setTypeId(e.target.value); load(e.target.value); }}>
            {types.map((tp) => <option key={tp.id} value={tp.id}>{tp.name}</option>)}
          </select>
        </div>
      )}

      {data.tables.map((table) => (
        <TableReview key={table.id} table={table} sections={sections} locale={locale}
          busy={busy} disabled={disabled} onSave={review} />
      ))}
    </section>
  );
}
