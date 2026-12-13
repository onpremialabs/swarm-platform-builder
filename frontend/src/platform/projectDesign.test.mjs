// node --test frontend/src/platform/projectDesign.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';

import {
  controlRows, moveAgent, removeAgent, removeControl, reviewLoop, updateAgent,
} from './projectDesign.js';

const diseno = Object.freeze({
  name: 'Contratos',
  agents: [{ name: 'a' }, { name: 'b' }, { name: 'c' }],
  controls: [
    { id: 'human_approval', params: {} },
    { id: 'review_loop', params: { threshold: 80, max_loops: 3 } },
  ],
});
const nombres = (d) => d.agents.map((a) => a.name);

test('editar un agente no toca los demás ni el original', () => {
  const d = updateAgent(diseno, 1, { instructions: 'nuevas' });
  assert.equal(d.agents[1].instructions, 'nuevas');
  assert.equal(d.agents[0], diseno.agents[0]);
  assert.equal(diseno.agents[1].instructions, undefined);
});

test('quitar y ordenar agentes', () => {
  assert.deepEqual(nombres(removeAgent(diseno, 1)), ['a', 'c']);
  assert.deepEqual(nombres(moveAgent(diseno, 2, -1)), ['a', 'c', 'b']);
  assert.deepEqual(nombres(moveAgent(diseno, 0, 1)), ['b', 'a', 'c']);
  assert.equal(moveAgent(diseno, 0, -1), diseno);
  assert.equal(moveAgent(diseno, 2, 1), diseno);
});

test('los controles obligatorios salen bloqueados y con su motivo', () => {
  const filas = controlRows(diseno, { human_approval: 'Va en todos.' });
  assert.deepEqual(filas.map((f) => [f.id, f.locked, f.reason]), [
    ['human_approval', true, 'Va en todos.'],
    ['review_loop', false, null],
  ]);
});

test('un obligatorio que falta se sigue enseñando', () => {
  const sin = removeControl(diseno, 'human_approval');
  const fila = controlRows(sin, { human_approval: 'Va en todos.' }).find((f) => f.id === 'human_approval');
  assert.equal(fila.missing, true);
});

test('el bucle de revisión sale de los parámetros del control', () => {
  assert.deepEqual(reviewLoop(diseno), { threshold: 80, maxLoops: 3 });
  assert.equal(reviewLoop(removeControl(diseno, 'review_loop')), null);
});
