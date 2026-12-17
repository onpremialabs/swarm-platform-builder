// Editor de la lista de componentes (SPEC-046 / T34.5 y T34.7): nombre y estado de cada uno, con el
// máximo y el largo que fija el catálogo. Lo usan el modal de ejecución y la confirmación de la lista
// propuesta desde la propuesta del autor. Un componente puede traer `evidence` (la cita de la
// propuesta que lo respalda): se muestra, y no forma parte de lo que se confirma.
import React from 'react';
import { Plus, X } from 'lucide-react';
import { useTranslation } from '../../i18n';
import { COMPONENT_STATUSES, emptyComponent } from '../../paperRun';

const hint = { fontSize: 'var(--font-size-xs)', color: 'var(--text-muted)' };

export default function ComponentListEditor({ components, onChange, max, maxName, invalid = false }) {
  const { t } = useTranslation();
  const update = (index, changes) => onChange(
    components.map((c, i) => (i === index ? { ...c, ...changes } : c)),
  );
  const remove = (index) => onChange(components.filter((_, i) => i !== index));
  const add = () => onChange([...components, emptyComponent()]);

  return (
    <>
      {components.length === 0 && (
        <div style={{ ...hint, padding: 'var(--space-2) 0' }}>{t('flowDesigner.runModal.paper.noComponents')}</div>
      )}
      <ul style={{ listStyle: 'none', margin: 0, padding: 0, display: 'flex', flexDirection: 'column', gap: 'var(--space-2)' }}>
        {components.map((c, i) => (
          <li key={i} style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 'var(--space-2)', alignItems: 'center' }}>
              <input className="input" style={{ flex: '1 1 9rem', minWidth: '9rem' }} value={c.name} maxLength={maxName}
                aria-label={t('flowDesigner.runModal.paper.componentName', { n: i + 1 })}
                aria-invalid={invalid && !c.name.trim() ? true : undefined}
                placeholder={t('flowDesigner.runModal.paper.componentPlaceholder')}
                onChange={(e) => update(i, { name: e.target.value })}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') { e.preventDefault(); if (components.length < max) add(); }
                }} />
              <select className="input" style={{ width: 'auto' }} value={c.status}
                aria-label={t('flowDesigner.runModal.paper.componentStatus', { n: i + 1 })}
                onChange={(e) => update(i, { status: e.target.value })}>
                {COMPONENT_STATUSES.map((s) => (
                  <option key={s} value={s}>{t(`flowDesigner.runModal.paper.status.${s}`)}</option>
                ))}
              </select>
              <button type="button" className="btn btn-ghost btn-sm"
                aria-label={t('flowDesigner.runModal.paper.removeComponent', { n: i + 1 })}
                onClick={() => remove(i)}>
                <X size={14} />
              </button>
            </div>
            {c.evidence && (
              <div style={hint}>{t('flowDesigner.runModal.paper.evidence', { text: c.evidence })}</div>
            )}
          </li>
        ))}
      </ul>
      <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-3)' }}>
        <button type="button" className="btn btn-secondary btn-sm" onClick={add} disabled={components.length >= max}>
          <Plus size={14} /> {t('flowDesigner.runModal.paper.addComponent')}
        </button>
        <span style={hint}>{t('flowDesigner.runModal.paper.count', { count: components.length, max })}</span>
      </div>
    </>
  );
}
