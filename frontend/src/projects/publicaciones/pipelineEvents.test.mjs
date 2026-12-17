import test from 'node:test';
import assert from 'node:assert/strict';
import {
  isAbstainedEvent, isAbstainedDone, abstentionNotice, settleUnrunSteps,
} from './pipelineEvents.js';

test('reconoce el aviso y el cierre por abstención', () => {
  assert.equal(isAbstainedEvent({ type: 'abstained', agent: 'investigador' }), true);
  assert.equal(isAbstainedEvent({ type: 'done' }), false);
  assert.equal(isAbstainedDone({ type: 'done', outcome: 'abstained' }), true);
});

test('un done normal no es una abstención', () => {
  assert.equal(isAbstainedDone({ type: 'done' }), false);
  assert.equal(isAbstainedDone({ type: 'done', outcome: 'completed' }), false);
  assert.equal(isAbstainedDone({ type: 'abstained', outcome: 'abstained' }), false);
  assert.equal(isAbstainedDone(undefined), false);
});

test('el aviso lleva k/N y el mensaje', () => {
  const n = abstentionNotice({ type: 'done', outcome: 'abstained', message: 'Sube fuentes', verified_sources: 1, min_sources: 3 });
  assert.deepEqual(n, { kind: 'abstained', message: 'Sube fuentes', verified: 1, min: 3 });
});

test('solo los pasos en espera pasan a no ejecutado', () => {
  const out = settleUnrunSteps([
    { id: 'investigador', status: 'abstained' },
    { id: 'redactor', status: 'waiting' },
    { id: 'x', status: 'completed', output: 'o' },
  ]);
  assert.deepEqual(out.map((s) => s.status), ['abstained', 'not_run', 'completed']);
});

import { coverageGapSections, isCoverageGapEvent, mergeCoverageGaps } from './pipelineEvents.js';

test('coverage_gap: se reconoce y se sanean las secciones y sus consultas', () => {
  assert.equal(isCoverageGapEvent({ type: 'coverage_gap' }), true);
  assert.equal(isCoverageGapEvent({ type: 'done' }), false);
  const secciones = coverageGapSections({
    type: 'coverage_gap',
    sections: [
      { section: 'problem', label: 'Problema', queries: ['q1', ' q1 ', '', 3, 'q2'] },
      { section: 'related_work', queries: undefined },
      { label: 'sin id' },
      null,
    ],
  });
  assert.deepEqual(secciones, [
    { section: 'problem', label: 'Problema', queries: ['q1', 'q2'] },
    { section: 'related_work', label: 'related_work', queries: [] },
  ]);
  assert.deepEqual(coverageGapSections({}), []);
  assert.deepEqual(coverageGapSections({ sections: 'x' }), []);
});

test('coverage_gap: una reejecución sustituye la sección en vez de duplicarla', () => {
  const a = [{ section: 'a', label: 'A', queries: ['x'] }, { section: 'b', label: 'B', queries: [] }];
  const b = [{ section: 'a', label: 'A', queries: ['y'] }];
  assert.deepEqual(mergeCoverageGaps(a, b).map((s) => [s.section, s.queries]), [['a', ['y']], ['b', []]]);
});
