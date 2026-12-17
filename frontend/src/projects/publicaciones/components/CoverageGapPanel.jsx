import React, { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { RotateCw, Search } from 'lucide-react';
import { agentsApi } from '../../../platform/api/agents';
import { mensajeDeCarga } from '../../../platform/api/errors';
import { useT } from '../i18n/useT';

/**
 * Secciones que quedaron sin evidencia sustantiva (SPEC-046 / AC10) y la oferta de buscar
 * candidatos verificados (SPEC-034) con las consultas de cada sección.
 *
 * Lo que este panel **no** hace es lo importante: no busca solo, no acepta nada y no cita nada. La
 * búsqueda la lanza la persona y solo crea candidatos en la biblioteca; para que cuenten, los acepta
 * en Documentos y reejecuta. El pipeline no se pausó: el texto ya dice que esas fuentes no aportan
 * evidencia, y el informe de la compuerta las lista.
 *
 * `onRerun` solo se ofrece cuando la ejecución terminó (`done`): reejecutar con una en curso no tiene
 * sentido.
 */
export default function CoverageGapPanel({ sections, done, onRerun }) {
  const { t } = useT();
  const [config, setConfig] = useState(null);
  const [configError, setConfigError] = useState(null);
  // por sección: { busy, error, found, existing, failed }
  const [results, setResults] = useState({});

  const loadConfig = useCallback(async () => {
    setConfigError(null);
    try {
      setConfig(await agentsApi.getLibrarySearchConfig());
    } catch (err) {
      setConfigError(mensajeDeCarga(err, t('coverage.configError')));
    }
  }, [t]);
  useEffect(() => { loadConfig(); }, [loadConfig]);

  if (!sections.length) return null;

  const patch = (id, changes) => setResults((r) => ({ ...r, [id]: { ...r[id], ...changes } }));

  const search = async (item) => {
    patch(item.section, { busy: true, error: null, found: null });
    let found = 0;
    let existing = 0;
    let failed = 0;
    try {
      for (const query of item.queries) {
        const res = await agentsApi.searchLibrary(query, config.sources || []);
        if (res.status === 'failed') failed += 1;
        found += res.new_candidates || 0;
        existing += res.already_in_library || 0;
      }
      patch(item.section, { busy: false, found, existing, failed });
    } catch (err) {
      const detail = err?.response?.data?.detail;
      patch(item.section, {
        busy: false,
        error: typeof detail === 'string' ? detail : mensajeDeCarga(err, t('coverage.searchError')),
      });
    }
  };

  const searched = Object.values(results).some((r) => (r.found ?? 0) > 0 || (r.existing ?? 0) > 0);

  return (
    <section aria-labelledby="coverage-gap-title" style={{
      margin: '0 0 var(--space-3)', padding: 'var(--space-4)',
      background: 'var(--status-warning-bg)', border: '1px solid var(--status-warning)',
      borderRadius: 'var(--radius-md)', fontSize: 'var(--font-size-sm)',
      display: 'flex', flexDirection: 'column', gap: 'var(--space-3)',
    }}>
      <div>
        <strong id="coverage-gap-title">{t('coverage.title', { count: sections.length })}</strong>{' '}
        {t('coverage.body')}
      </div>

      {configError && (
        <div role="alert" style={{ color: 'var(--status-error)' }}>
          {configError}{' '}
          <button type="button" className="btn btn-ghost btn-sm" onClick={loadConfig}>{t('coverage.retry')}</button>
        </div>
      )}
      {!config && !configError && <p role="status" style={{ margin: 0 }}>{t('coverage.checking')}</p>}
      {config && !config.enabled && (
        <p role="status" style={{ margin: 0 }}>
          {t('coverage.disabled', { reason: config.message || t('coverage.disabledDefault') })}
        </p>
      )}

      <ul style={{ listStyle: 'none', margin: 0, padding: 0, display: 'flex', flexDirection: 'column', gap: 'var(--space-3)' }}>
        {sections.map((item) => {
          const r = results[item.section] || {};
          return (
            <li key={item.section} style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
              <strong>{item.label}</strong>
              {item.queries.length > 0 && (
                <details style={{ fontSize: 'var(--font-size-xs)' }}>
                  <summary style={{ cursor: 'pointer', color: 'var(--text-secondary)' }}>{t('coverage.queries')}</summary>
                  <ul style={{ margin: '4px 0 0', paddingLeft: 'var(--space-4)' }}>
                    {item.queries.map((q) => <li key={q}>{q}</li>)}
                  </ul>
                </details>
              )}
              {config?.enabled && item.queries.length > 0 && (
                <div>
                  <button type="button" className="btn btn-secondary btn-sm" disabled={r.busy}
                    onClick={() => search(item)}>
                    <Search size={13} /> {r.busy ? t('coverage.searching') : t('coverage.search')}
                  </button>
                </div>
              )}
              <div aria-live="polite">
                {r.error && <span role="alert" style={{ color: 'var(--status-error)' }}>{r.error}</span>}
                {r.found !== undefined && r.found !== null && !r.error && (
                  <span>
                    {r.failed > 0
                      ? t('coverage.someFailed')
                      : r.found === 0 ? t('coverage.noNew') : t('coverage.newCandidates', { count: r.found })}
                    {r.existing > 0 && <>{' '}{t('coverage.alreadyIn', { count: r.existing })}</>}
                  </span>
                )}
              </div>
            </li>
          );
        })}
      </ul>

      <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-2)' }}>
        <span style={{ fontSize: 'var(--font-size-xs)', color: 'var(--text-secondary)' }}>
          {searched ? t('coverage.nextAfterSearch') : t('coverage.nextSteps')}
        </span>
        <Link to="/dashboard/documents" target="_blank" rel="noopener" className="btn btn-secondary btn-sm">
          {t('coverage.review')}
        </Link>
        {done ? (
          <button type="button" className="btn btn-primary btn-sm" onClick={onRerun}>
            <RotateCw size={13} /> {t('coverage.rerun')}
          </button>
        ) : (
          <span style={{ fontSize: 'var(--font-size-xs)', color: 'var(--text-muted)' }}>{t('coverage.rerunWhenDone')}</span>
        )}
      </div>
    </section>
  );
}
