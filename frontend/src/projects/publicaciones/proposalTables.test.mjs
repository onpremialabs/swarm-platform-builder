import test from 'node:test';
import assert from 'node:assert/strict';
import {
  addColumn, addRow, apiCode, changes, measurementsSection, removeColumn, removeRow, sameGrid,
  sectionExists, sectionTitle, setCell, shownSection, squareGrid, tableState, unconfirmedIds,
} from './proposalTables.js';

const grid = { header: ['a', 'b'], rows: [['1', '2'], ['3', '4']] };

test('el estado visible distingue descartada, sin leer, sin confirmar y confirmada', () => {
  assert.equal(tableState({ status: 'discarded', readable: true }), 'discarded');
  assert.equal(tableState({ status: 'confirmed', readable: false }), 'unreadable');
  assert.equal(tableState({ status: 'pending', readable: true }), 'pending');
  assert.equal(tableState({ status: 'confirmed', readable: true }), 'confirmed');
});

test('editar la cuadrícula no toca la original', () => {
  const editada = setCell(grid, 0, 1, 'X');
  assert.deepEqual(editada.rows[0], ['1', 'X']);
  assert.deepEqual(grid.rows[0], ['1', '2']);
  assert.deepEqual(setCell(grid, -1, 0, 'H').header, ['H', 'b']);
});

test('filas y columnas se añaden y quitan manteniendo la cuadrícula rectangular', () => {
  const g = addColumn(addRow(grid));
  assert.deepEqual(g.header, ['a', 'b', '']);
  assert.ok(g.rows.every((r) => r.length === 3) && g.rows.length === 3);
  const h = removeColumn(removeRow(g, 0), 0);
  assert.deepEqual(h.header, ['b', '']);
  assert.ok(h.rows.every((r) => r.length === 2) && h.rows.length === 2);
});

test('changes solo manda lo que cambió', () => {
  const saved = { caption: 'c', ...grid, section: null, measurements: false };
  assert.equal(changes(saved, { ...saved }), null);
  assert.deepEqual(changes(saved, { ...saved, section: 'problem' }), { section: 'problem' });
  assert.deepEqual(changes(saved, { ...saved, measurements: true, caption: 'd' }), { caption: 'd', measurements: true });
  const out = changes(saved, { ...saved, ...setCell(grid, 1, 1, '9') });
  assert.deepEqual(Object.keys(out).sort(), ['header', 'rows']);
  assert.equal(sameGrid(grid, setCell(grid, 1, 1, '9')), false);
});

test('la sección mostrada es la elegida, o la sugerida, o ninguna', () => {
  assert.equal(shownSection({ section: 'a', suggested_section: 'b' }), 'a');
  assert.equal(shownSection({ section: null, suggested_section: 'b' }), 'b');
  assert.equal(shownSection({}), '');
});

test('las secciones se leen en el idioma de la interfaz y se detecta la de mediciones', () => {
  const secciones = [
    { id: 'p', titles: { es: ['Problema'], en: ['Problem'] } },
    { id: 'm', titles: { es: ['Evidencia preliminar'], en: ['Preliminary evidence'] }, measurements: true },
  ];
  assert.equal(sectionTitle(secciones[1], 'en'), 'Preliminary evidence');
  assert.equal(sectionTitle(secciones[0], 'fr'), 'Problema');
  assert.equal(measurementsSection(secciones).id, 'm');
  assert.equal(measurementsSection([secciones[0]]), null);
  assert.equal(sectionExists(secciones, 'zzz'), false);
  assert.equal(sectionExists(secciones, null), true);
});

test('las pendientes son las que no están confirmadas ni descartadas', () => {
  const tablas = [{ id: 't1', status: 'pending' }, { id: 't2', status: 'confirmed' }, { id: 't3', status: 'discarded' }];
  assert.deepEqual(unconfirmedIds(tablas), ['t1']);
  assert.equal(apiCode({ response: { data: { detail: { code: 'table_unreadable' } } } }), 'table_unreadable');
  assert.equal(apiCode(new Error('x')), null);
});

test('una tabla con filas desiguales se completa con celdas vacías, sin inventar contenido', () => {
  const t = squareGrid({ id: 't', header: ['a', 'b', 'c'], rows: [['1', '2'], ['3', '4', '5', '6']] });
  assert.deepEqual(t.header, ['a', 'b', 'c', '']);
  assert.deepEqual(t.rows, [['1', '2', '', ''], ['3', '4', '5', '6']]);
  const ok = { header: ['a'], rows: [['1']] };
  assert.deepEqual(squareGrid(ok), ok);
});
