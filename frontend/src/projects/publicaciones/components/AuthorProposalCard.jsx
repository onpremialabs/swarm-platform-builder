import React, { useCallback, useEffect, useRef, useState } from 'react';
import { FileText, Trash2, Upload } from 'lucide-react';
import toast from 'react-hot-toast';
import { articlesApi } from '../api/articles';
import { useT } from '../i18n/useT';
import ComponentsFromProposal from './ComponentsFromProposal';

const KNOWN = ['proposal_format_unsupported', 'proposal_unreadable', 'proposal_too_large', 'proposal_too_many_tables'];

// Propuesta del autor (SPEC-046/AC21): guía el texto, pero no es una fuente.
export default function AuthorProposalCard({ articleId, disabled = false, onChange }) {
  const { t } = useT();
  const input = useRef(null);
  const [proposal, setProposal] = useState(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    articlesApi.getProposal(articleId).then(d => setProposal(d.proposal)).catch(() => setProposal(null));
  }, [articleId]);
  useEffect(() => { load(); }, [load]);
  // La página pinta las tablas de la propuesta en la columna ancha: la tarjeta le dice cuál hay.
  useEffect(() => { onChange?.(proposal); }, [proposal]); // eslint-disable-line react-hooks/exhaustive-deps

  const fail = (err) => {
    const code = err?.response?.data?.detail?.code;
    toast.error(t(KNOWN.includes(code) ? `proposal.errors.${code}` : 'proposal.errors.fallback'));
  };

  const onFile = async (event) => {
    const file = event.target.files?.[0];
    event.target.value = '';
    if (!file) return;
    if (proposal && !window.confirm(t('proposal.confirmReplace'))) return;
    setBusy(true);
    try {
      const res = await articlesApi.uploadProposal(articleId, file);
      setProposal(res.proposal);
      toast.success(t(res.replaced ? 'proposal.replaced' : 'proposal.uploaded'));
    } catch (err) {
      fail(err);
    } finally {
      setBusy(false);
    }
  };

  const remove = async () => {
    if (!window.confirm(t('proposal.confirmRemove'))) return;
    setBusy(true);
    try {
      await articlesApi.deleteProposal(articleId);
      setProposal(null);
      toast.success(t('proposal.removed'));
    } catch (err) {
      fail(err);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="card">
      <div style={{ fontWeight: 600, fontSize: 'var(--font-size-sm)', marginBottom: 'var(--space-2)' }}>
        {t('proposal.title')}
      </div>
      <div style={{ fontSize: 'var(--font-size-xs)', color: 'var(--text-muted)', marginBottom: 'var(--space-3)' }}>
        {t('proposal.help')}
      </div>
      <div style={{ fontSize: 'var(--font-size-sm)', marginBottom: 'var(--space-3)' }}>
        <FileText size={14} aria-hidden="true" />{' '}
        {proposal ? t('proposal.current', { filename: proposal.filename }) : t('proposal.none')}
      </div>
      <input ref={input} type="file" accept=".tex,.md,.pdf" onChange={onFile} hidden
        aria-label={t('proposal.upload')} />
      <div style={{ display: 'flex', gap: 'var(--space-2)' }}>
        <button className="btn btn-secondary btn-sm" disabled={busy || disabled}
          onClick={() => input.current?.click()}>
          <Upload size={14} aria-hidden="true" />{' '}
          {busy ? t('proposal.uploading') : t(proposal ? 'proposal.replace' : 'proposal.upload')}
        </button>
        {proposal && (
          <button className="btn btn-ghost btn-sm" disabled={busy || disabled} onClick={remove}>
            <Trash2 size={14} aria-hidden="true" /> {t('proposal.remove')}
          </button>
        )}
      </div>
      {proposal && <ComponentsFromProposal key={proposal.uploaded_at} articleId={articleId} />}
    </div>
  );
}
