// Declarar un documento «aportado por el autor» — SPEC-032 AC17 / T20.16 (#725).
//
// Lógica pura (sin React ni axios) para poder probarla con `node --test`. Los tipos son los
// mismos que `DOCUMENT_TYPES` del backend (`models/library_document.py`); el backend rechaza
// el resto, así que esta lista solo decide qué se ofrece.

export const DOCUMENT_TYPES = ['draft', 'report', 'thesis', 'dataset', 'other'];
export const DEFAULT_DOCUMENT_TYPE = 'other';

export function normalizeDocumentType(value) {
  return DOCUMENT_TYPES.includes(value) ? value : DEFAULT_DOCUMENT_TYPE;
}

/** Cuerpo de `POST .../author-provided`. El tipo solo viaja al declarar. */
export function authorProvidedPayload(declared = true, documentType) {
  if (!declared) return { declared: false };
  return { declared: true, document_type: normalizeDocumentType(documentType) };
}

/** Clave i18n del tipo, o null si la ficha no lo trae (p. ej. fichas anteriores). */
export function documentTypeKey(value) {
  return DOCUMENT_TYPES.includes(value) ? `library.documentType.${value}` : null;
}
