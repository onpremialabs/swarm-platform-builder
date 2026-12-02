import test from 'node:test';
import assert from 'node:assert/strict';
import {
  DEFAULT_DOCUMENT_TYPE, DOCUMENT_TYPES, authorProvidedPayload, documentTypeKey, normalizeDocumentType,
} from './authorProvided.js';

test('el tipo elegido viaja en el cuerpo al declarar', () => {
  for (const type of DOCUMENT_TYPES) {
    assert.deepEqual(authorProvidedPayload(true, type), { declared: true, document_type: type });
  }
});

test('sin tipo o con uno desconocido se usa «other»', () => {
  assert.equal(DEFAULT_DOCUMENT_TYPE, 'other');
  assert.deepEqual(authorProvidedPayload(true), { declared: true, document_type: 'other' });
  assert.equal(normalizeDocumentType('zzz'), 'other');
});

test('al revocar no se envía tipo', () => {
  assert.deepEqual(authorProvidedPayload(false, 'thesis'), { declared: false });
});

test('clave i18n solo para tipos conocidos', () => {
  assert.equal(documentTypeKey('thesis'), 'library.documentType.thesis');
  assert.equal(documentTypeKey(null), null);
  assert.equal(documentTypeKey('x'), null);
});
