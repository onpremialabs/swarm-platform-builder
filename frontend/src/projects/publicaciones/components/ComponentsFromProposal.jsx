import React, { useCallback, useEffect, useState } from 'react';
import { ListChecks } from 'lucide-react';
import toast from 'react-hot-toast';
import { articlesApi } from '../api/articles';
import { useT } from '../i18n/useT';
import { useTranslation } from '../../../platform/i18n';
import { ErrorState, LoadingState } from '../../../platform/components/ui/states';
import ComponentListEditor from '../../../platform/components/flow/ComponentListEditor';
import { cleanComponents } from '../../../platform/paperRun';

const hint = { fontSize: 'var(--font-size-xs)', color: 'var(--text-muted)' };
const KNOWN = ['proposal_changed', 'components_required', 'proposal_missing', 'type_without_components'];

// Lista de componentes propuesta desde la propuesta del autor (SPEC-046/AC14). Proponer no guarda
// nada: la lista se ve, se corrige y solo al confirmarla se guarda y empieza a usarse.
export default function ComponentsFromProposal({ articleId }) {
  const { t } = useT();
  const { t: tp } = useTranslation();
  const [info, setInfo] = useState(null);
  const [loadError, setLoadError] = useState(false);
  const [draft, setDraft] = useState(null);   // { components, basedOn, notes } mientras se revisa
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState(null);

  const load = useCallback(() => {
    setLoadError(false);
    articlesApi.getComponents(articleId).then(setInfo).catch(() => setLoadError(true));
  }, [articleId]);
  useEffect(() => { load(); }, [load]);

  if (loadError) {
    return <ErrorState title={t('proposalComponents.loadError')} onRetry={load}
      retryLabel={t('proposalComponents.retry')} />;
  }
  if (!info) return <LoadingState compact label={t('proposalComponents.loading')} />;
  if (!info.uses_components) return null;

  const fail = (err) => {
    const code = err?.response?.data?.detail?.code;
    toast.error(t(KNOWN.includes(code) ? `proposalComponents.errors.${code}` : 'proposalComponents.errors.fallback'));
  };

  const propose = async () => {
    setBusy(true);
    setProblem(null);
    try {
      const res = await articlesApi.proposeComponents(articleId);
      setDraft({ components: res.components, basedOn: res.based_on, notes: { dropped: res.dropped, truncated: res.truncated } });
      if (res.reason) toast(t(`proposalComponents.errors.${res.reason}`));
    } catch (err) {
      fail(err);
    } finally {
      setBusy(false);
    }
  };

  const edit = () => {
    setProblem(null);
    setDraft({ components: info.components, basedOn: null, notes: {} });
  };

  const confirm = async () => {
    const clean = cleanComponents(draft.components);
    if (clean.length > info.max_components) { setProblem('too_many_components'); return; }
    if (clean.some((c) => c.name.length > info.max_component_name)) { setProblem('component_name_too_long'); return; }
    if (info.requires_components && clean.length === 0) { setProblem('components_required'); return; }
    setBusy(true);
    setProblem(null);
    try {
      const res = await articlesApi.confirmComponents(articleId, clean, draft.basedOn);
      setInfo({ ...info, components: res.components });
      setDraft(null);
      toast.success(t('proposalComponents.confirmed'));
    } catch (err) {
      fail(err);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div style={{ marginTop: 'var(--space-4)', paddingTop: 'var(--space-3)', borderTop: '1px solid var(--border-subtle)' }}>
      <div style={{ fontWeight: 600, fontSize: 'var(--font-size-sm)', marginBottom: 'var(--space-2)' }}>
        <ListChecks size={14} aria-hidden="true" /> {t('proposalComponents.title')}
      </div>
      <div style={{ ...hint, marginBottom: 'var(--space-3)' }}>{t('proposalComponents.help')}</div>

      {draft ? (
        <div role="group" aria-label={t('proposalComponents.draftTitle')}
          style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-2)' }}>
          <div style={{ fontSize: 'var(--font-size-sm)', fontWeight: 600, color: 'var(--status-warning)' }}>
            {t('proposalComponents.draftTitle')}
          </div>
          <div style={hint}>{t('proposalComponents.draftHelp')}</div>
          {draft.notes.dropped > 0 && <div style={hint}>{t('proposalComponents.dropped', { count: draft.notes.dropped })}</div>}
          {draft.notes.truncated && <div style={hint}>{t('proposalComponents.truncated')}</div>}
          <ComponentListEditor components={draft.components} max={info.max_components}
            maxName={info.max_component_name} invalid={problem === 'components_required'}
            onChange={(components) => setDraft({ ...draft, components })} />
          {problem && (
            <div role="alert" style={{ fontSize: 'var(--font-size-sm)', color: 'var(--status-error)' }}>
              {t(`proposalComponents.errors.${problem}`, { max: info.max_components, maxName: info.max_component_name })}
            </div>
          )}
          <div style={{ display: 'flex', gap: 'var(--space-2)' }}>
            <button type="button" className="btn btn-primary btn-sm" disabled={busy} onClick={confirm}>
              {busy ? t('proposalComponents.confirming') : t('proposalComponents.confirm')}
            </button>
            <button type="button" className="btn btn-ghost btn-sm" disabled={busy} onClick={() => setDraft(null)}>
              {t('proposalComponents.discard')}
            </button>
          </div>
        </div>
      ) : (
        <>
          <div style={{ fontSize: 'var(--font-size-xs)', fontWeight: 600, marginBottom: 'var(--space-1)' }}>
            {t('proposalComponents.confirmedTitle')}
          </div>
          {info.components.length === 0 ? (
            <div style={hint}>{t('proposalComponents.noneConfirmed')}</div>
          ) : (
            <ul style={{ margin: 0, paddingLeft: 'var(--space-4)', fontSize: 'var(--font-size-sm)' }}>
              {info.components.map((c, i) => (
                <li key={i}>{c.name} <span style={hint}>({tp(`flowDesigner.runModal.paper.status.${c.status}`)})</span></li>
              ))}
            </ul>
          )}
          <div style={{ display: 'flex', gap: 'var(--space-2)', marginTop: 'var(--space-3)' }}>
            <button type="button" className="btn btn-secondary btn-sm" disabled={busy} onClick={propose}>
              {busy ? t('proposalComponents.proposing') : t('proposalComponents.propose')}
            </button>
            {info.components.length > 0 && (
              <button type="button" className="btn btn-ghost btn-sm" disabled={busy} onClick={edit}>
                {t('proposalComponents.editConfirmed')}
              </button>
            )}
          </div>
        </>
      )}
    </div>
  );
}
