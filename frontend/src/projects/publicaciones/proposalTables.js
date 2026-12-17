// Revisión de las tablas de la propuesta del autor (SPEC-046 / T34.8, AC16 y AC22). Funciones puras,
// sin React ni i18n, para probarlas con `node --test`.
//
// El servidor es quien decide qué se usa (confirmada y legible) y quien aplica los límites: aquí solo
// se edita la cuadrícula y se explica el estado a la persona.

/** Código del 422 de ejecución por tablas de más (AC22): son claves de `proposalTables.problem.*`. */
export const LIMIT_PROBLEMS = ['too_many_tables', 'too_many_cells'];

/** Estado visible de una tabla; las claves son `proposalTables.state.*`. */
export function tableState(table) {
  if (!table) return 'pending';
  if (table.status === 'discarded') return 'discarded';
  if (!table.readable) return 'unreadable';
  return table.status === 'confirmed' ? 'confirmed' : 'pending';
}

/** Título legible de una sección en el idioma de la interfaz (el primero de sus títulos). */
export function sectionTitle(section, locale) {
  const titles = section?.titles || {};
  return (titles[locale] || titles.es || [section?.id || ''])[0];
}

/** Sección que se muestra seleccionada: la elegida, o la sugerida por el encabezado, o ninguna. */
export const shownSection = (table) => table?.section ?? table?.suggested_section ?? '';

/** ¿La sección elegida existe en el tipo que se está mirando? */
export const sectionExists = (sections, id) => !id || (sections || []).some((s) => s.id === id);

/** La sección de mediciones del tipo, si la declara. */
export const measurementsSection = (sections) => (sections || []).find((s) => s.measurements) || null;

const clone = (grid) => ({ header: [...grid.header], rows: grid.rows.map((r) => [...r]) });

/**
 * Cuadrícula rectangular: lo que se leyó de una tabla con filas desiguales se completa con celdas
 * vacías para poder corregirla celda a celda. No inventa contenido: las celdas añadidas están vacías
 * y la persona decide qué poner en ellas.
 */
export function squareGrid(table) {
  const width = Math.max(table.header.length, ...table.rows.map((r) => r.length), 1);
  const pad = (row) => [...row, ...Array(width - row.length).fill('')];
  return { ...table, header: pad(table.header), rows: table.rows.map(pad) };
}

/** Cambia una celda; `row = -1` es la cabecera. */
export function setCell(grid, row, col, value) {
  const next = clone(grid);
  if (row < 0) next.header[col] = value;
  else next.rows[row][col] = value;
  return next;
}

export function addRow(grid) {
  const next = clone(grid);
  next.rows.push(next.header.map(() => ''));
  return next;
}

export function removeRow(grid, row) {
  const next = clone(grid);
  next.rows.splice(row, 1);
  return next;
}

export function addColumn(grid) {
  const next = clone(grid);
  next.header.push('');
  next.rows.forEach((r) => r.push(''));
  return next;
}

export function removeColumn(grid, col) {
  const next = clone(grid);
  next.header.splice(col, 1);
  next.rows.forEach((r) => r.splice(col, 1));
  return next;
}

export const sameGrid = (a, b) => JSON.stringify([a.header, a.rows]) === JSON.stringify([b.header, b.rows]);

/** Lo que cambió respecto a lo guardado: el cuerpo de la petición de guardar, o `null` si nada. */
export function changes(saved, draft) {
  const out = {};
  if ((draft.caption ?? '') !== (saved.caption ?? '')) out.caption = draft.caption ?? '';
  if (!sameGrid(saved, draft)) { out.header = draft.header; out.rows = draft.rows; }
  if ((draft.section ?? null) !== (saved.section ?? null)) out.section = draft.section ?? null;
  if (Boolean(draft.measurements) !== Boolean(saved.measurements)) out.measurements = Boolean(draft.measurements);
  return Object.keys(out).length ? out : null;
}

/** Tablas que no están confirmadas ni descartadas: las que el botón «descartar las pendientes» quita. */
export const unconfirmedIds = (tables) => (tables || [])
  .filter((t) => t.status !== 'discarded' && t.status !== 'confirmed').map((t) => t.id);

/** Código de un error de la API de tablas (`detail.code`), o `null`. */
export const apiCode = (err) => err?.response?.data?.detail?.code || null;
