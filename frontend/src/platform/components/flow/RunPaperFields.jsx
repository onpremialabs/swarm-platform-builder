// Tipo de paper y lista de componentes del modal de ejecución (SPEC-046 / T34.5, AC2 y AC8).
//
// Los tipos salen de lo que declara el proyecto (`catalog`): este componente no conoce ninguno.
// Con un solo tipo (o ninguno) no pinta nada. La lista de componentes se ofrece solo para los
// tipos que no son el por defecto, y el tipo que la exige lo dice y la pide antes de lanzar.
import React, { useId } from 'react';
import { Plus, X } from 'lucide-react';
import { useTranslation } from '../../i18n';
import { COMPONENT_STATUSES, emptyComponent, hasChoice, isCustomType, selectedType } from '../../paperRun';

const hint = { fontSize: 'var(--font-size-xs)', color: 'var(--text-muted)' };

export default function RunPaperFields({
  catalog, typeId, onTypeChange, components, onComponentsChange, problem,
}) {
  const { t } = useTranslation();
  const uid = useId();
  if (!catalog) return null;

  const type = selectedType(catalog, typeId);
  const custom = isCustomType(catalog, typeId);
  const max = catalog.max_components;
  const maxName = catalog.max_component_name;
  const listProblem = problem === 'components_required' || problem === 'too_many_components'
    || problem === 'component_name_too_long';

  const update = (index, changes) => onComponentsChange(
    components.map((c, i) => (i === index ? { ...c, ...changes } : c)),
  );
  const remove = (index) => onComponentsChange(components.filter((_, i) => i !== index));
  const add = () => onComponentsChange([...components, emptyComponent()]);

  return (
    <>
      {hasChoice(catalog) && (
        <div className="input-group">
          <label htmlFor={`${uid}-type`} className="input-label">{t('flowDesigner.runModal.paper.typeLabel')}</label>
          <select id={`${uid}-type`} className="input" value={type?.id || ''}
            onChange={(e) => onTypeChange(e.target.value)}>
            {catalog.types.map((tp) => <option key={tp.id} value={tp.id}>{tp.name}</option>)}
          </select>
          <div style={hint}>
            {custom ? t('flowDesigner.runModal.paper.typeHelpCustom') : t('flowDesigner.runModal.paper.typeHelpDefault')}
          </div>
        </div>
      )}

      {custom && (
        <fieldset className="input-group" aria-describedby={`${uid}-help`}
          style={{ border: 0, padding: 0, margin: 0, minWidth: 0 }}>
          <legend className="input-label" style={{ padding: 0 }}>
            {t('flowDesigner.runModal.paper.componentsLabel')}
            <span style={{ fontWeight: 400, color: 'var(--text-muted)', marginLeft: 6 }}>
              {type.requires_components ? t('flowDesigner.runModal.paper.required') : t('flowDesigner.runModal.optional')}
            </span>
          </legend>
          <div id={`${uid}-help`} style={hint}>
            {type.requires_components
              ? t('flowDesigner.runModal.paper.componentsHelpRequired')
              : t('flowDesigner.runModal.paper.componentsHelp')}
          </div>
          {components.length === 0 && (
            <div style={{ ...hint, padding: 'var(--space-2) 0' }}>{t('flowDesigner.runModal.paper.noComponents')}</div>
          )}
          <ul style={{ listStyle: 'none', margin: 0, padding: 0, display: 'flex', flexDirection: 'column', gap: 'var(--space-2)' }}>
            {components.map((c, i) => (
              <li key={i} style={{ display: 'flex', gap: 'var(--space-2)', alignItems: 'center' }}>
                <input className="input" style={{ flex: 1, minWidth: 0 }} value={c.name} maxLength={maxName}
                  aria-label={t('flowDesigner.runModal.paper.componentName', { n: i + 1 })}
                  aria-invalid={listProblem && !c.name.trim() ? true : undefined}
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
              </li>
            ))}
          </ul>
          <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-3)' }}>
            <button type="button" className="btn btn-secondary btn-sm" onClick={add} disabled={components.length >= max}>
              <Plus size={14} /> {t('flowDesigner.runModal.paper.addComponent')}
            </button>
            <span style={hint}>{t('flowDesigner.runModal.paper.count', { count: components.length, max })}</span>
          </div>
        </fieldset>
      )}

      {problem && (
        <div role="alert" style={{ fontSize: 'var(--font-size-sm)', color: 'var(--status-error)' }}>
          {t(`flowDesigner.runModal.paper.error.${problem}`, { max, maxName, type: type?.name })}
        </div>
      )}
    </>
  );
}
