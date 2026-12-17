import test from 'node:test';
import assert from 'node:assert/strict';
import {
  PROBLEM, cleanComponents, hasChoice, isCustomType, paperRunFields, paperRunProblem,
  paperRunRequest, runErrorCode, selectedType,
} from './paperRun.js';

const catalogo = {
  default: 'a',
  max_components: 3,
  max_component_name: 5,
  types: [
    { id: 'a', name: 'A', requires_components: false, requires_description: false },
    { id: 'b', name: 'B', requires_components: false, requires_description: true },
    { id: 'c', name: 'C', requires_components: true, requires_description: true },
  ],
};
const sinTipos = { default: null, types: [] };

test('solo se ofrece elegir con varios tipos', () => {
  assert.equal(hasChoice(catalogo), true);
  assert.equal(hasChoice(sinTipos), false);
  assert.equal(hasChoice({ default: 'a', types: [catalogo.types[0]] }), false);
  assert.equal(hasChoice(null), false);
});

test('sin tipo elegido vale el por defecto, y un id desconocido también', () => {
  assert.equal(selectedType(catalogo, undefined).id, 'a');
  assert.equal(selectedType(catalogo, 'zzz').id, 'a');
  assert.equal(selectedType(sinTipos, 'a'), null);
  assert.equal(isCustomType(catalogo, 'a'), false);
  assert.equal(isCustomType(catalogo, 'c'), true);
});

test('el tipo por defecto y el proyecto sin tipos no piden nada ni mandan nada (AC3)', () => {
  assert.equal(paperRunProblem(catalogo, 'a', '', []), null);
  assert.equal(paperRunProblem(sinTipos, 'a', '', []), null);
  assert.deepEqual(paperRunRequest(catalogo, 'a', [{ name: 'x' }]), {});
  assert.deepEqual(paperRunRequest(sinTipos, 'a', [{ name: 'x' }]), {});
});

test('AC8: el tipo que exige componentes no se lanza sin lista, antes que sin descripción', () => {
  assert.equal(paperRunProblem(catalogo, 'c', '', []), PROBLEM.COMPONENTS_REQUIRED);
  assert.equal(paperRunProblem(catalogo, 'c', 'texto', [{ name: '   ', status: 'planned' }]), PROBLEM.COMPONENTS_REQUIRED);
  assert.equal(paperRunProblem(catalogo, 'c', '', [{ name: 'api' }]), PROBLEM.DESCRIPTION_REQUIRED);
  assert.equal(paperRunProblem(catalogo, 'c', 'texto', [{ name: 'api' }]), null);
});

test('un tipo propio pide descripción aunque no pida lista', () => {
  assert.equal(paperRunProblem(catalogo, 'b', '  ', []), PROBLEM.DESCRIPTION_REQUIRED);
  assert.equal(paperRunProblem(catalogo, 'b', 'algo', []), null);
});

test('los límites vienen del catálogo: más de N filas o un nombre largo', () => {
  const filas = (n) => Array.from({ length: n }, (_, i) => ({ name: `c${i}` }));
  assert.equal(paperRunProblem(catalogo, 'b', 'd', filas(4)), PROBLEM.TOO_MANY);
  assert.equal(paperRunProblem(catalogo, 'b', 'd', filas(3)), null);
  assert.equal(paperRunProblem(catalogo, 'b', 'd', [{ name: 'abcdef' }]), PROBLEM.NAME_TOO_LONG);
  assert.equal(paperRunProblem(catalogo, 'b', 'd', [{ name: 'abcde' }]), null);
});

test('la lista se limpia: sin espacios, sin filas vacías y con estado válido', () => {
  assert.deepEqual(
    cleanComponents([{ name: ' api ', status: 'implemented' }, { name: '' }, { name: 'ui', status: 'raro' }, null]),
    [{ name: 'api', status: 'implemented' }, { name: 'ui', status: 'planned' }],
  );
  assert.deepEqual(cleanComponents(undefined), []);
});

test('la petición lleva el tipo y la lista limpia; el estado de navegación vuelve a campos', () => {
  const req = paperRunRequest(catalogo, 'c', [{ name: ' api ', status: 'implemented' }]);
  assert.deepEqual(req, { paperType: 'c', components: [{ name: 'api', status: 'implemented' }] });
  assert.deepEqual(paperRunFields(req), { paper_type: 'c', components: [{ name: 'api', status: 'implemented' }] });
  assert.deepEqual(paperRunFields({}), {});
  assert.deepEqual(paperRunFields(undefined), {});
  // una lista vacía se manda: vaciarla es una decisión
  assert.deepEqual(paperRunFields({ paperType: 'b', components: [] }), { paper_type: 'b', components: [] });
});

test('solo se explican los códigos de ejecución conocidos', () => {
  const err = (status, code) => ({ response: { status, data: { detail: { code } } } });
  assert.equal(runErrorCode(err(422, 'components_required')), 'components_required');
  assert.equal(runErrorCode(err(422, 'description_required')), 'description_required');
  assert.equal(runErrorCode(err(409, 'paper_type_needs_writer')), 'paper_type_needs_writer');
  assert.equal(runErrorCode(err(422, 'missing_models')), null);
  assert.equal(runErrorCode(err(500, 'components_required')), null);
  assert.equal(runErrorCode(new Error('x')), null);
});
