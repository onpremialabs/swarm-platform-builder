import test from 'node:test';
import assert from 'node:assert/strict';
import { loadLastRun, saveLastRun } from './lastRun.js';

const almacen = () => {
  const m = new Map();
  return { getItem: (k) => m.get(k) ?? null, setItem: (k, v) => m.set(k, v) };
};
const datos = {
  title: 'T', description: 'D', outline: 'E', keywords: ['a', 'b'],
  paperType: 'x', components: [{ name: 'api', status: 'implemented' }],
};

test('se recupera lo guardado, solo para la misma persona y proyecto', () => {
  const s = almacen();
  saveLastRun('u1', 'p1', datos, s);
  assert.deepEqual(loadLastRun('u1', 'p1', s), datos);
  assert.equal(loadLastRun('u2', 'p1', s), null);
  assert.equal(loadLastRun('u1', 'p2', s), null);
});

test('un dato corrupto o un almacenamiento roto no rompen el formulario', () => {
  const s = almacen();
  s.setItem('last-run:u1:p1', '{roto');
  assert.equal(loadLastRun('u1', 'p1', s), null);
  const roto = { getItem: () => { throw new Error(); }, setItem: () => { throw new Error(); } };
  assert.equal(loadLastRun('u1', 'p1', roto), null);
  saveLastRun('u1', 'p1', datos, roto);
});

test('un guardado anterior sin tipo ni componentes se recupera con valores vacíos', () => {
  const s = almacen();
  s.setItem('last-run:u1:p1', JSON.stringify({ title: 'T', keywords: [] }));
  const r = loadLastRun('u1', 'p1', s);
  assert.equal(r.paperType, '');
  assert.deepEqual(r.components, []);
});

test('los componentes guardados con forma rara se descartan o se corrigen', () => {
  const s = almacen();
  s.setItem('last-run:u1:p1', JSON.stringify({
    components: [{ name: 'a', status: 'otro' }, { name: 3 }, null, { name: 'b', status: 'implemented' }],
  }));
  assert.deepEqual(loadLastRun('u1', 'p1', s).components, [
    { name: 'a', status: 'planned' }, { name: 'b', status: 'implemented' },
  ]);
});
