// Lógica pura del menú «Exportar» (SPEC-039 / T27.7): qué acciones ofrecer, con qué
// parámetros pedirlas y qué avisar tras descargar. Sin React ni red, para poder probarla
// con `node --test` (exportMenu.test.mjs). El componente (components/ExportMenu.jsx) solo
// pinta lo que esto decide; el contrato es el de `GET /articles/{id}/exports`.

/** Formato del catálogo de plantillas que hace falta para cada descarga que admite `?template=`. */
const TEMPLATE_FORMAT = { tex: 'latex', zip: 'latex', pdf: 'pdf' };

/** Descargas que conoce el menú, en el orden en que se muestran. `path` es el recurso del backend. */
export const EXPORT_KINDS = [
  { kind: 'zip', path: 'paper.zip', ext: 'zip' },
  { kind: 'tex', path: 'paper.tex', ext: 'tex' },
  { kind: 'bib', path: 'paper.bib', ext: 'bib' },
  { kind: 'csl', path: 'paper.csl.json', ext: 'csl.json' },
  { kind: 'pdf', path: 'paper.pdf', ext: 'pdf' },
  { kind: 'docx', path: 'paper.docx', ext: 'docx' },
];

const KIND_BY_NAME = Object.fromEntries(EXPORT_KINDS.map((k) => [k.kind, k]));

/** Ruta relativa del recurso de una descarga, o `null` si el formato no existe. */
export function exportPath(articleId, kind) {
  const k = KIND_BY_NAME[kind];
  return k ? `/api/v1/articles/${articleId}/${k.path}` : null;
}

/** Nombre de respaldo si el servidor no manda Content-Disposition. */
export function fallbackFilename(kind) {
  return `articulo.${KIND_BY_NAME[kind]?.ext ?? kind}`;
}

/** Plantillas elegibles (las que vienen en `templates`), sin entradas mal formadas. */
export function selectableTemplates(info) {
  return (info?.templates || []).filter((t) => t && typeof t.id === 'string' && t.id);
}

/** Id de la plantilla por defecto que declara el backend (`default: true`), o `null`. */
export function defaultTemplateId(info) {
  const list = selectableTemplates(info);
  return (list.find((t) => t.default) || list[0])?.id ?? null;
}

/** El selector solo tiene sentido si hay algo que elegir: con solo `generic` no se muestra. */
export function hasTemplateChoice(info) {
  return selectableTemplates(info).length > 1;
}

/** Valida la elección contra el catálogo actual; si ya no existe vuelve a la por defecto. */
export function resolveTemplateId(info, chosen) {
  const list = selectableTemplates(info);
  return list.some((t) => t.id === chosen) ? chosen : defaultTemplateId(info);
}

/** Solo se enlaza a `https:`: la URL viene de la configuración del proyecto, pero no se da por buena. */
export function safeOfficialUrl(url) {
  if (typeof url !== 'string') return null;
  try {
    const u = new URL(url);
    return u.protocol === 'https:' ? u.href : null;
  } catch {
    return null;
  }
}

/** Entradas solo-enlace: nombre, licencia y URL https. Las de URL no válida se descartan. */
export function officialTemplates(info) {
  return (info?.official_templates || [])
    .map((t) => ({ id: t?.id, name: t?.name, license: t?.license, url: safeOfficialUrl(t?.official_url) }))
    .filter((t) => t.id && t.url);
}

/**
 * Acciones del menú a partir de `GET /exports`. Cada una lleva `draft` (¿es borrador?), y, si
 * admite plantilla, `templated` y `blocked` (la plantilla elegida no soporta el formato).
 * PDF solo si el backend lo lista en `formats` (motor TeX disponible).
 */
export function buildActions(info, templateId = null) {
  const formats = new Set(info?.formats || []);
  const draft = info?.mode === 'draft';
  const chosen = selectableTemplates(info).find((t) => t.id === templateId);
  return EXPORT_KINDS.filter((k) => formats.has(k.kind)).map((k) => {
    const need = TEMPLATE_FORMAT[k.kind];
    const templated = Boolean(need);
    const blocked = templated && Boolean(chosen) && Array.isArray(chosen.formats) && !chosen.formats.includes(need);
    return { kind: k.kind, draft, templated, blocked };
  });
}

/** El proyecto no ofrece nada que descargar (sin formatos declarados o sin texto). */
export function isEmptyExports(info) {
  return !(info?.formats || []).length;
}

/**
 * Parámetros de consulta de una descarga: `draft=true` en modo borrador (el backend responde 409
 * sin él) y `template=<id>` solo si la acción lo admite y no es la plantilla por defecto.
 */
export function downloadParams(info, kind, templateId = null) {
  const params = {};
  if (info?.mode === 'draft') params.draft = true;
  if (TEMPLATE_FORMAT[kind] && templateId && templateId !== defaultTemplateId(info)) params.template = templateId;
  return params;
}

/** Cabecera numérica del servidor → entero >= 0, o 0 si falta o no es un número. */
function count(headers, name) {
  const raw = headers?.[name];
  const n = Number.parseInt(Array.isArray(raw) ? raw[0] : raw, 10);
  return Number.isFinite(n) && n > 0 ? n : 0;
}

/**
 * Avisos no bloqueantes tras una descarga, a partir de las cabeceras de la respuesta
 * (X-Docx-Figures-Omitted, X-Export-Omitted-References). Devuelve `[{key, n}]`, vacío si no hay.
 */
export function downloadNotices(headers) {
  const out = [];
  const figures = count(headers, 'x-docx-figures-omitted');
  if (figures) out.push({ key: 'detail.exportNoticeFigures', n: figures });
  const refs = count(headers, 'x-export-omitted-references');
  if (refs) out.push({ key: 'detail.exportNoticeRefs', n: refs });
  return out;
}

/**
 * Cómo explicar un fallo de descarga. `key` es la clave i18n; `serverDetail` solo se rellena para
 * los fallos del motor del PDF (422/503/504), cuyo motivo ayuda y se pinta como texto (React escapa).
 * `reload` pide recargar `/exports`: un 409 significa que el modo cambió desde que se cargó.
 */
export function classifyDownloadError(err) {
  const status = err?.response?.status;
  const detail = err?.response?.data?.detail;
  const code = detail && typeof detail === 'object' ? detail.code : undefined;
  if (status === 409) return { key: 'detail.exportErrorDraftOnly', reload: true };
  if (status === 422 && (code === 'unknown_template' || code === 'template_format_unsupported')) {
    return { key: 'detail.exportErrorTemplate', reload: true };
  }
  if (status === 403) return { key: 'detail.exportErrorForbidden' };
  if (status === 404) return { key: 'detail.exportErrorNotFound' };
  if ([422, 503, 504].includes(status) && typeof detail === 'string') {
    return { key: 'detail.downloadError', serverDetail: detail };
  }
  return { key: 'detail.downloadError' };
}
