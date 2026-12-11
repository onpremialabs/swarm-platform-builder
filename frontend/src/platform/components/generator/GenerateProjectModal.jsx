// «Generar automáticamente»: describir la necesidad, responder lo que falte y
// revisar la propuesta (SPEC-045 / T33.8). Hasta aprobarla no existe proyecto.
import React, { useState } from 'react';
import { Loader } from 'lucide-react';
import Modal from '../ui/Modal';
import DesignReview from './DesignReview';
import { projectDesignsApi } from '../../api/projectDesigns';
import { mensajeDeCarga } from '../../api/errors';
import { useTranslation } from '../../i18n';

const NEED_QUESTION = {
  objective: 'generator.need.objective',
  inputs: 'generator.need.inputs',
  expected_output: 'generator.need.expected_output',
};

const RISK_QUESTION = {
  affects_people: 'generator.riskQuestion.affects_people',
  personal_data: 'generator.riskQuestion.personal_data',
  external_publication: 'generator.riskQuestion.external_publication',
};

export default function GenerateProjectModal({ onClose, onCreated }) {
  const { t } = useTranslation();
  const [view, setView] = useState(null);
  const [text, setText] = useState('');
  const [risk, setRisk] = useState({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  const send = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const next = view
        ? await projectDesignsApi.answer(view.id, text.trim(), risk)
        : await projectDesignsApi.open(text.trim());
      setView(next);
      setText('');
      setRisk({});
    } catch (err) {
      // Lo escrito se queda: un fallo del modelo no gasta el turno.
      setError(mensajeDeCarga(err, t('generator.sendError')));
    }
    setBusy(false);
  };

  const restart = () => { setView(null); setError(null); };

  const close = () => {
    if (view && view.status !== 'failed' && !window.confirm(t('generator.confirmClose'))) return;
    onClose();
  };

  const status = view?.status;
  const canSend = view ? Boolean(text.trim()) || Object.keys(risk).length > 0 : Boolean(text.trim());

  return (
    <Modal onClose={close} size="lg"
      title={status === 'proposed' ? t('generator.reviewTitle') : t('generator.title')}>
      <div className="modal-body">
        {status === 'proposed' && <DesignReview view={view} onCreated={onCreated} />}

        {status === 'failed' && (
          <>
            <p role="alert" style={{ color: 'var(--error)', margin: 0 }}>{t('generator.failed')}</p>
            <p style={{ color: 'var(--text-muted)', margin: 0 }}>{view.error?.reason}</p>
            <button type="button" className="btn btn-secondary" onClick={restart}>
              {t('generator.restart')}
            </button>
          </>
        )}

        {(!view || status === 'open') && (
          <form onSubmit={send} style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-4)' }}>
            {view && (
              <>
                {view.turns.filter((turn) => turn.role === 'user' && turn.text).map((turn, i) => (
                  <p key={i} className="card" style={{ margin: 0, whiteSpace: 'pre-wrap' }}>{turn.text}</p>
                ))}
                {view.missing.length > 0 && (
                  <ul aria-live="polite" style={{ margin: 0 }}>
                    {view.missing.map((need) => <li key={need}>{t(NEED_QUESTION[need])}</li>)}
                  </ul>
                )}
                {Object.keys(view.risk_questions).map((key) => (
                  <fieldset key={key} style={{ border: 'none', padding: 0, margin: 0 }}>
                    <legend>{t(RISK_QUESTION[key])}</legend>
                    {[true, false].map((value) => (
                      <label key={String(value)} style={{ marginRight: 'var(--space-4)' }}>
                        <input type="radio" name={key} checked={risk[key] === value}
                          onChange={() => setRisk({ ...risk, [key]: value })} />{' '}
                        {value ? t('generator.yes') : t('generator.no')}
                      </label>
                    ))}
                  </fieldset>
                ))}
                <p style={{ color: 'var(--text-muted)', fontSize: 'var(--font-size-xs)', margin: 0 }}>
                  {t('generator.turns', { used: view.turns_used, max: view.max_turns })}
                </p>
              </>
            )}
            <div className="input-group">
              <label className="input-label" htmlFor="design-text">
                {view ? t('generator.answerLabel') : t('generator.describeLabel')}
              </label>
              <textarea id="design-text" className="input" rows={5} value={text}
                maxLength={view ? 4000 : 8000}
                placeholder={view ? undefined : t('generator.describePlaceholder')}
                onChange={(e) => setText(e.target.value)} />
            </div>
            {error && <p role="alert" style={{ color: 'var(--error)', margin: 0 }}>{error}</p>}
            <button type="submit" className="btn btn-primary" disabled={busy || !canSend}>
              {busy && <Loader style={{ animation: 'spin 1s linear infinite' }} />}
              {view ? t('generator.send') : t('generator.start')}
            </button>
          </form>
        )}
      </div>
    </Modal>
  );
}
