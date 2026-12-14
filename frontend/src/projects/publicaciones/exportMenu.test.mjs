import test from 'node:test';
import assert from 'node:assert/strict';
import {
  buildActions, classifyDownloadError, defaultTemplateId, downloadNotices, downloadParams,
  exportPath, fallbackFilename, hasTemplateChoice, isEmptyExports, officialTemplates,
  resolveTemplateId, safeOfficialUrl,
} from './exportMenu.js';

const GENERIC = { id: 'generic', name: 'Genérica', license: 'MIT', formats: ['latex', 'pdf'], default: true };
const TWO = { id: 'two-column', name: 'Dos columnas', license: 'Apache-2.0', formats: ['latex'], default: false };
const info = (extra = {}) => ({
  formats: ['tex', 'bib', 'csl', 'zip', 'docx', 'pdf'], mode: 'final', reasons: [], figures: 0,
  templates: [GENERIC, TWO], official_templates: [], ...extra,
});

test('solo se ofrecen los formatos que el proyecto declara, en orden estable', () => {
  assert.deepEqual(buildActions(info()).map((a) => a.kind), ['zip', 'tex', 'bib', 'csl', 'pdf', 'docx']);
  assert.deepEqual(buildActions(info({ formats: ['docx'] })).map((a) => a.kind), ['docx']);
  assert.deepEqual(buildActions(info({ formats: ['tex', 'bib', 'csl', 'zip'] })).map((a) => a.kind), ['zip', 'tex', 'bib', 'csl']);
  assert.deepEqual(buildActions(info({ formats: ['inventado'] })), []);
  assert.equal(isEmptyExports({ formats: [] }), true);
  assert.equal(isEmptyExports(undefined), true);
  assert.equal(isEmptyExports(info()), false);
});

test('el modo borrador marca todas las acciones y añade ?draft=true; el final no', () => {
  const draft = info({ mode: 'draft', reasons: ['not_approved'] });
  assert.ok(buildActions(draft).every((a) => a.draft === true));
  assert.ok(buildActions(info()).every((a) => a.draft === false));
  for (const kind of ['zip', 'tex', 'bib', 'csl', 'pdf', 'docx']) {
    assert.equal(downloadParams(draft, kind).draft, true, kind);
    assert.equal(downloadParams(info(), kind).draft, undefined, kind);
  }
});

test('template solo viaja si no es la por defecto y solo en .tex, .zip y .pdf', () => {
  const i = info();
  assert.equal(defaultTemplateId(i), 'generic');
  for (const kind of ['tex', 'zip', 'pdf']) {
    assert.equal(downloadParams(i, kind, 'two-column').template, 'two-column', kind);
    assert.equal(downloadParams(i, kind, 'generic').template, undefined, kind);
    assert.equal(downloadParams(i, kind, null).template, undefined, kind);
  }
  for (const kind of ['bib', 'csl', 'docx']) {
    assert.equal(downloadParams(i, kind, 'two-column').template, undefined, kind);
  }
  // si la por defecto del proyecto es otra, elegir generic sí se envía
  const otra = info({ templates: [{ ...GENERIC, default: false }, { ...TWO, default: true }] });
  assert.equal(downloadParams(otra, 'zip', 'generic').template, 'generic');
  assert.equal(downloadParams(otra, 'zip', 'two-column').template, undefined);
});

test('una plantilla que no soporta el formato bloquea esa acción y no las demás', () => {
  const acciones = Object.fromEntries(buildActions(info(), 'two-column').map((a) => [a.kind, a]));
  assert.equal(acciones.pdf.blocked, true);   // two-column solo declara latex
  assert.equal(acciones.tex.blocked, false);
  assert.equal(acciones.zip.blocked, false);
  assert.equal(acciones.docx.blocked, false);
  assert.equal(acciones.docx.templated, false);
});

test('el selector solo aparece si hay más de una plantilla elegible', () => {
  assert.equal(hasTemplateChoice(info()), true);
  assert.equal(hasTemplateChoice(info({ templates: [GENERIC] })), false);
  assert.equal(hasTemplateChoice(info({ templates: [] })), false);
  assert.equal(hasTemplateChoice({ formats: ['docx'] }), false);
});

test('la elección se valida contra el catálogo y cae a la por defecto', () => {
  assert.equal(resolveTemplateId(info(), 'two-column'), 'two-column');
  assert.equal(resolveTemplateId(info(), 'desaparecida'), 'generic');
  assert.equal(resolveTemplateId(info({ templates: [] }), 'x'), null);
});

test('las plantillas oficiales solo se enlazan por https', () => {
  assert.equal(safeOfficialUrl('https://example.org/tpl'), 'https://example.org/tpl');
  assert.equal(safeOfficialUrl('http://example.org'), null);
  assert.equal(safeOfficialUrl('javascript:alert(1)'), null);
  assert.equal(safeOfficialUrl('//example.org'), null);
  assert.equal(safeOfficialUrl(undefined), null);
  const lista = officialTemplates(info({ official_templates: [
    { id: 'ieee', name: 'IEEE', license: 'propietaria', official_url: 'https://www.ieee.org/tpl' },
    { id: 'mala', name: 'Mala', official_url: 'javascript:alert(1)' },
  ] }));
  assert.deepEqual(lista.map((t) => t.id), ['ieee']);
});

test('las rutas de descarga salen del contrato del backend', () => {
  assert.equal(exportPath('abc', 'csl'), '/api/v1/articles/abc/paper.csl.json');
  assert.equal(exportPath('abc', 'zip'), '/api/v1/articles/abc/paper.zip');
  assert.equal(exportPath('abc', 'docx'), '/api/v1/articles/abc/paper.docx');
  assert.equal(exportPath('abc', '../x'), null);
  assert.equal(fallbackFilename('csl'), 'articulo.csl.json');
});

test('los avisos salen de las cabeceras y no aparecen si valen 0 o no son números', () => {
  assert.deepEqual(downloadNotices({ 'x-docx-figures-omitted': '2', 'x-export-omitted-references': '3' }), [
    { key: 'detail.exportNoticeFigures', n: 2 }, { key: 'detail.exportNoticeRefs', n: 3 },
  ]);
  assert.deepEqual(downloadNotices({ 'x-docx-figures-omitted': '0', 'x-export-omitted-references': '0' }), []);
  assert.deepEqual(downloadNotices({ 'x-export-omitted-references': '<b>x</b>' }), []);
  assert.deepEqual(downloadNotices({}), []);
  assert.deepEqual(downloadNotices(undefined), []);
});

test('los errores de descarga se traducen sin devolver valores del servidor salvo en fallos del PDF', () => {
  const e = (status, detail) => ({ response: { status, data: { detail } } });
  assert.deepEqual(classifyDownloadError(e(409, { code: 'draft_only' })), { key: 'detail.exportErrorDraftOnly', reload: true });
  assert.deepEqual(classifyDownloadError(e(422, { code: 'unknown_template', message: '<img src=x>' })), { key: 'detail.exportErrorTemplate', reload: true });
  assert.deepEqual(classifyDownloadError(e(422, { code: 'template_format_unsupported' })), { key: 'detail.exportErrorTemplate', reload: true });
  assert.deepEqual(classifyDownloadError(e(403, 'Forbidden')), { key: 'detail.exportErrorForbidden' });
  assert.deepEqual(classifyDownloadError(e(404, 'x')), { key: 'detail.exportErrorNotFound' });
  assert.deepEqual(classifyDownloadError(e(422, 'No se pudo compilar el PDF: fallo')), { key: 'detail.downloadError', serverDetail: 'No se pudo compilar el PDF: fallo' });
  assert.deepEqual(classifyDownloadError(e(500, 'boom')), { key: 'detail.downloadError' });
  assert.deepEqual(classifyDownloadError(new Error('red')), { key: 'detail.downloadError' });
});
