import test from 'node:test';
import assert from 'node:assert/strict';

// gate.js importa el catálogo del proyecto (JSX); aquí solo se prueba la lógica pura,
// así que se extrae la función sin cargar el módulo entero.
import { readFileSync } from 'node:fs';

const src = readFileSync(new URL('./gate.js', import.meta.url), 'utf8');
const body = src.match(/export function isSelfApproved[\s\S]*?\n}\n/)[0].replace('export ', '');
const isSelfApproved = new Function(`${body}; return isSelfApproved;`)();

test('avisa solo con self_approved true e informe', () => {
  assert.equal(isSelfApproved({ report: { id: 1 }, current: true, self_approved: true, notice: 'x' }), true);
});
test('no avisa si el backend no lo manda o es falso', () => {
  assert.equal(isSelfApproved({ report: { id: 1 }, current: true }), false);
  assert.equal(isSelfApproved({ report: { id: 1 }, self_approved: false }), false);
  assert.equal(isSelfApproved({ report: { id: 1 }, self_approved: 'true' }), false);
});
test('no avisa sin informe ni datos', () => {
  assert.equal(isSelfApproved({ report: null, self_approved: true }), false);
  assert.equal(isSelfApproved(null), false);
  assert.equal(isSelfApproved(undefined), false);
});
