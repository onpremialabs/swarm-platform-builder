// Tipo de paper y componentes de una ejecución (SPEC-046 / T34.5). Funciones puras, sin React ni
// i18n, para probarlas con `node --test`.
//
// Los tipos los declara el proyecto (`GET /flows/paper-types`): aquí no hay ningún nombre de tipo.
// Las reglas que se repiten del backend (`platform/paper_run.py`) vienen en esa misma respuesta
// —`requires_components`, `requires_description` y los límites—, de modo que la interfaz avisa
// antes de lanzar y el 422 del servidor queda como red de seguridad, no como único control.

export const COMPONENT_STATUSES = ['implemented', 'planned'];
export const DEFAULT_COMPONENT_STATUS = 'planned';

/** Problemas que impiden lanzar; son también las claves de `paperRun.error.*` en el catálogo. */
export const PROBLEM = {
  COMPONENTS_REQUIRED: 'components_required',
  DESCRIPTION_REQUIRED: 'description_required',
  TOO_MANY: 'too_many_components',
  NAME_TOO_LONG: 'component_name_too_long',
};

/** Códigos de 422 de la ejecución que la pantalla de ejecución sabe explicar. */
export const RUN_ERROR_CODES = ['components_required', 'description_required', 'unknown_paper_type',
  'paper_type_needs_writer', 'paper_type_changed_on_resume', 'too_many_tables', 'too_many_cells'];

const LIMITES = { max_components: 50, max_component_name: 200 };

/** Solo se ofrece elegir si el proyecto declara más de un tipo. */
export const hasChoice = (catalog) => (catalog?.types?.length || 0) > 1;

/** El tipo elegido, o el por defecto; `null` si el proyecto no declara tipos. */
export function selectedType(catalog, id) {
  const types = catalog?.types || [];
  return types.find((t) => t.id === id) || types.find((t) => t.id === catalog?.default) || null;
}

/** ¿El tipo elegido pide lo propio del tipo (descripción, lista)? Solo los que no son el por defecto. */
export const isCustomType = (catalog, id) => {
  const t = selectedType(catalog, id);
  return Boolean(t) && t.id !== catalog.default;
};

export const emptyComponent = () => ({ name: '', status: DEFAULT_COMPONENT_STATUS });

/** Lista limpia para enviar: nombres sin espacios sobrantes y sin filas vacías. */
export function cleanComponents(list) {
  return (Array.isArray(list) ? list : [])
    .map((c) => ({
      name: String(c?.name ?? '').trim(),
      status: COMPONENT_STATUSES.includes(c?.status) ? c.status : DEFAULT_COMPONENT_STATUS,
    }))
    .filter((c) => c.name);
}

/**
 * Lo primero que impide lanzar, o `null`. Mismo orden que el servidor: lista antes que descripción.
 * Un proyecto sin tipos, o el tipo por defecto, no pide nada (AC3).
 */
export function paperRunProblem(catalog, typeId, description, components) {
  if (!isCustomType(catalog, typeId)) return null;
  const type = selectedType(catalog, typeId);
  const limits = { ...LIMITES, ...(catalog || {}) };
  const clean = cleanComponents(components);
  if (clean.length > limits.max_components) return PROBLEM.TOO_MANY;
  if (clean.some((c) => c.name.length > limits.max_component_name)) return PROBLEM.NAME_TOO_LONG;
  if (type.requires_components && clean.length === 0) return PROBLEM.COMPONENTS_REQUIRED;
  if (type.requires_description && !String(description || '').trim()) return PROBLEM.DESCRIPTION_REQUIRED;
  return null;
}

/**
 * Lo que se añade a la petición de ejecución. Sin tipos, o con el tipo por defecto, no se manda
 * nada: el pipeline recibe lo mismo que antes (AC3). Un tipo propio manda el tipo y la lista
 * (vacía incluida: la persona la vació a propósito).
 */
export function paperRunRequest(catalog, typeId, components) {
  if (!isCustomType(catalog, typeId)) return {};
  return { paperType: selectedType(catalog, typeId).id, components: cleanComponents(components) };
}

/** Del estado de navegación a los campos de `AgentRunRequest`. */
export const paperRunFields = (state) => ({
  ...(state?.paperType ? { paper_type: state.paperType } : {}),
  ...(Array.isArray(state?.components) ? { components: state.components } : {}),
});

/** Código del 422 de ejecución (`detail.code`), si es uno de los que se explican. */
export function runErrorCode(err) {
  const code = err?.response?.data?.detail?.code;
  return err?.response?.status === 422 || err?.response?.status === 409
    ? (RUN_ERROR_CODES.includes(code) ? code : null)
    : null;
}
