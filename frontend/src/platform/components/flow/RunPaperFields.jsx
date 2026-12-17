// Tipo de paper y lista de componentes del modal de ejecución (SPEC-046 / T34.5, AC2 y AC8).
//
// Los tipos salen de lo que declara el proyecto (`catalog`): este componente no conoce ninguno.
// Con un solo tipo (o ninguno) no pinta nada. La lista de componentes se ofrece solo para los
// tipos que no son el por defecto, y el tipo que la exige lo dice y la pide antes de lanzar.
import React, { useId } from 'react';
import { useTranslation } from '../../i18n';
import { hasChoice, isCustomType, selectedType } from '../../paperRun';
import ComponentListEditor from './ComponentListEditor';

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
          <ComponentListEditor components={components} onChange={onComponentsChange} max={max}
            maxName={maxName} invalid={listProblem} />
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
