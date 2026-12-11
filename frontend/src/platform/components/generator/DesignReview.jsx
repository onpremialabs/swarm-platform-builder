// Revisión de la propuesta antes de aprobarla (SPEC-045 / T33.8 / AC12, AC13).
//
// Cada cambio se manda al backend, que revalida el diseño entero. Los cambios se
// guardan en fila para que una respuesta antigua no pise a una nueva, y aprobar
// guarda primero lo que haya en pantalla: nunca se aprueba algo distinto de lo
// que se está viendo.
import React, { useRef, useState } from 'react';
import { ArrowDown, ArrowUp, Loader, Lock, Trash2, X } from 'lucide-react';
import { projectDesignsApi } from '../../api/projectDesigns';
import { mensajeDeCarga } from '../../api/errors';
import { useTranslation } from '../../i18n';
import {
  controlRows, moveAgent, removeAgent, removeControl, reviewLoop, updateAgent,
} from '../../projectDesign';

const CONTROL_LABEL = {
  human_approval: 'generator.control.human_approval',
  review_loop: 'generator.control.review_loop',
  source_abstention: 'generator.control.source_abstention',
  scientific_gate: 'generator.control.scientific_gate',
};

const RISK_LABEL = {
  low: 'generator.riskLevel.low',
  medium: 'generator.riskLevel.medium',
  high: 'generator.riskLevel.high',
};

const muted = { color: 'var(--text-muted)', fontSize: 'var(--font-size-xs)', margin: 0 };
const row = { display: 'flex', alignItems: 'center', gap: 'var(--space-2)' };

export default function DesignReview({ view, onCreated }) {
  const { t } = useTranslation();
  const [draft, setDraft] = useState(view.design);
  const [validation, setValidation] = useState(view.validation);
  const [error, setError] = useState(null);
  const [approving, setApproving] = useState(false);
  const latest = useRef(view.design);
  const queue = useRef(Promise.resolve(true));

  /** Guarda `design` detrás de lo que esté pendiente. Resuelve a «¿quedó guardado?». */
  const save = (design) => {
    queue.current = queue.current.then(async () => {
      try {
        const result = await projectDesignsApi.edit(view.id, design);
        if (design === latest.current) {
          setError(null);
          // Si el esquema no cuadra no vienen los obligatorios: se conservan.
          setValidation((previous) => ({
            ...result.validation,
            required_controls: Object.keys(result.validation.required_controls).length
              ? result.validation.required_controls : previous.required_controls,
            risk: result.validation.risk || previous.risk,
          }));
        }
        return result.saved;
      } catch (err) {
        setError(mensajeDeCarga(err, t('generator.saveError')));
        return false;
      }
    });
    return queue.current;
  };

  const edit = (design) => { latest.current = design; setDraft(design); };
  const editAndSave = (design) => { edit(design); save(design); };

  const approve = async () => {
    setApproving(true);
    if (await save(latest.current)) {
      try {
        onCreated(await projectDesignsApi.approve(view.id));
        return;
      } catch (err) {
        setError(mensajeDeCarga(err, t('generator.approveError')));
      }
    }
    setApproving(false);
  };

  const loop = reviewLoop(draft);
  const required = validation.required_controls;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-5)' }}>
      <div className="input-group">
        <label className="input-label" htmlFor="design-name">{t('generator.projectName')}</label>
        <input
          id="design-name" className="input" maxLength={255} value={draft.name}
          onChange={(e) => edit({ ...draft, name: e.target.value })}
          onBlur={() => save(latest.current)}
        />
        <p style={muted}>{draft.description}</p>
      </div>

      <section aria-label={t('generator.flow')}>
        <h4>{t('generator.flow')}</h4>
        <p style={{ margin: 0 }}>{draft.agents.map((a) => a.name).join(' → ')}</p>
        {loop && <p style={muted}>{t('generator.loop', loop)}</p>}
      </section>

      <section aria-label={t('generator.agents')} style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-3)' }}>
        <h4>{t('generator.agents')}</h4>
        {draft.agents.map((agent, i) => (
          <fieldset key={i} className="card" style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-2)' }}>
            <div style={row}>
              <input
                className="input" style={{ flex: 1 }} maxLength={64} value={agent.name}
                aria-label={t('generator.agentName', { position: i + 1 })}
                // Los agentes de un equipo no cambian de nombre.
                readOnly={Boolean(draft.team)}
                onChange={(e) => edit(updateAgent(draft, i, { name: e.target.value }))}
                onBlur={() => save(latest.current)}
              />
              <button type="button" className="btn btn-ghost btn-sm btn-icon" disabled={i === 0}
                aria-label={t('generator.moveUp', { name: agent.name })}
                onClick={() => editAndSave(moveAgent(draft, i, -1))}>
                <ArrowUp />
              </button>
              <button type="button" className="btn btn-ghost btn-sm btn-icon" disabled={i === draft.agents.length - 1}
                aria-label={t('generator.moveDown', { name: agent.name })}
                onClick={() => editAndSave(moveAgent(draft, i, 1))}>
                <ArrowDown />
              </button>
              <button type="button" className="btn btn-ghost btn-sm btn-icon"
                aria-label={t('generator.removeAgent', { name: agent.name })}
                onClick={() => editAndSave(removeAgent(draft, i))}>
                <Trash2 />
              </button>
            </div>
            <p style={muted}>{agent.description}</p>
            <textarea
              className="input" rows={4} maxLength={8000} value={agent.instructions}
              aria-label={t('generator.instructions', { name: agent.name })}
              onChange={(e) => edit(updateAgent(draft, i, { instructions: e.target.value }))}
              onBlur={() => save(latest.current)}
            />
          </fieldset>
        ))}
      </section>

      <section aria-label={t('generator.controls')} style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-2)' }}>
        <h4>{t('generator.controls')}</h4>
        {validation.risk && (
          <p style={muted}>{t('generator.risk', { level: t(RISK_LABEL[validation.risk.level]) })}</p>
        )}
        {controlRows(draft, required).map((control) => (
          <div key={control.id} className="card" style={{ ...row, justifyContent: 'space-between' }}>
            <div>
              <strong>{CONTROL_LABEL[control.id] ? t(CONTROL_LABEL[control.id]) : control.id}</strong>
              <p style={muted}>{control.reason || t('generator.optionalControl')}</p>
            </div>
            {control.locked ? (
              <span className="badge badge-draft" style={row}>
                <Lock size={12} /> {t('generator.locked')}
              </span>
            ) : (
              <button type="button" className="btn btn-ghost btn-sm"
                onClick={() => editAndSave(removeControl(draft, control.id))}>
                <X /> {t('generator.removeControl')}
              </button>
            )}
          </div>
        ))}
        <p style={muted}>{t('generator.notChecked')}</p>
      </section>

      {!validation.valid && (
        <div role="alert" style={{ color: 'var(--error)' }}>
          <strong>{t('generator.invalid')}</strong>
          <ul>
            {validation.issues.map((issue, i) => <li key={i}>{issue.message}</li>)}
          </ul>
          <button type="button" className="btn btn-secondary btn-sm"
            onClick={() => editAndSave(view.design)}>
            {t('generator.restore')}
          </button>
        </div>
      )}
      {error && <p role="alert" style={{ color: 'var(--error)', margin: 0 }}>{error}</p>}

      <button type="button" className="btn btn-primary" disabled={!validation.valid || approving} onClick={approve}>
        {approving && <Loader style={{ animation: 'spin 1s linear infinite' }} />}
        {t('generator.approve')}
      </button>
    </div>
  );
}
