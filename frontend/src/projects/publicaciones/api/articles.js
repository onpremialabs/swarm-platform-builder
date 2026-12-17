import api from '../../../platform/api/client';
import { downloadNotices, exportPath, fallbackFilename } from '../exportMenu';

export const articlesApi = {
  list: (params) => api.get('/api/v1/articles', { params }).then(r => r.data),
  get: (id) => api.get(`/api/v1/articles/${id}`).then(r => r.data),
  create: (data) => api.post('/api/v1/articles', data).then(r => r.data),
  update: (id, data) => api.put(`/api/v1/articles/${id}`, data).then(r => r.data),
  delete: (id) => api.delete(`/api/v1/articles/${id}`).then(r => r.data),
  submit: (id) => api.post(`/api/v1/articles/${id}/submit`).then(r => r.data),
  approve: (id) => api.post(`/api/v1/articles/${id}/approve`).then(r => r.data),
  // `comment` es un parámetro de consulta en el backend, no un cuerpo JSON.
  reject: (id, comment) =>
    api.post(`/api/v1/articles/${id}/reject`, null, { params: { comment } }).then(r => r.data),
  publish: (id) => api.post(`/api/v1/articles/${id}/publish`).then(r => r.data),
  // Compuerta de publicación (SPEC-032): último informe y si describe el texto actual.
  gateReport: (id) => api.get(`/api/v1/articles/${id}/gate-report`).then(r => r.data),
  reevaluateGate: (id) => api.post(`/api/v1/articles/${id}/gate-report`).then(r => r.data),
  // Aporta a mano el DOI de una referencia (índice del informe, desde 1) y reevalúa.
  setSourceDoi: (id, index, doi) =>
    api.put(`/api/v1/articles/${id}/gate-report/sources/${index}`, { doi }).then(r => r.data),
  // Mapa de citas vigente (SPEC-035): estado, extracto y documento/página de cada cita.
  citations: (id) => api.get(`/api/v1/articles/${id}/citations`).then(r => r.data),
  // Confirmación manual del autor: registra quién y cuándo, sin cambiar el veredicto automático.
  confirmCitation: (id, linkId) =>
    api.post(`/api/v1/articles/${id}/citations/${linkId}/confirm`).then(r => r.data),
  // Propuesta del autor (SPEC-046/AC21): guía el texto y no es una fuente. Subir otra la sustituye.
  getProposal: (id) => api.get(`/api/v1/articles/${id}/proposal`).then(r => r.data),
  uploadProposal: (id, file) => {
    const form = new FormData();
    form.append('file', file);
    return api.post(`/api/v1/articles/${id}/proposal`, form, {
      headers: { 'Content-Type': 'multipart/form-data' },
    }).then(r => r.data);
  },
  deleteProposal: (id) => api.delete(`/api/v1/articles/${id}/proposal`),
  // Tablas de la propuesta (SPEC-046/T34.8): se revisan antes de ejecutar y la revisión se guarda.
  getProposalTables: (id, paperType) =>
    api.get(`/api/v1/articles/${id}/proposal/tables`, { params: paperType ? { paper_type: paperType } : {} })
      .then(r => r.data),
  reviewProposalTable: (id, tableId, changes) =>
    api.patch(`/api/v1/articles/${id}/proposal/tables/${tableId}`, changes).then(r => r.data),
  discardProposalTables: (id, ids) =>
    api.post(`/api/v1/articles/${id}/proposal/tables/discard`, { ids }).then(r => r.data),
  // Lista de componentes (SPEC-046/AC14): proponer no guarda nada; solo confirmar la guarda.
  getComponents: (id) => api.get(`/api/v1/articles/${id}/components`).then(r => r.data),
  proposeComponents: (id) => api.post(`/api/v1/articles/${id}/components/propose`).then(r => r.data),
  confirmComponents: (id, components, basedOn) =>
    api.put(`/api/v1/articles/${id}/components`, { components, based_on: basedOn ?? null }).then(r => r.data),
  // Autor humano responsable (FW V13): sin él no se puede aprobar.
  setResponsibleAuthor: (id, userId) =>
    api.put(`/api/v1/articles/${id}/responsible-author`, { user_id: userId }).then(r => r.data),
  // reviewer_identifier can be an email address or a full name
  assignReviewer: (id, reviewerIdentifier) =>
    api.post(`/api/v1/articles/${id}/assign-reviewer`, { reviewer_identifier: reviewerIdentifier }).then(r => r.data),

  // Run the formateador agent on the current article body and save the result
  formatBody: (id) =>
    api.post(`/api/v1/articles/${id}/format-body`).then(r => r.data),

  // Fetch the printable paper-layout HTML (string) for the article
  getPaper: (id) =>
    api.get(`/api/v1/articles/${id}/paper`, { responseType: 'text' }).then(r => r.data),

  // Descargas disponibles según `output.formats` del proyecto (SPEC-044 / T32.7):
  // `{formats: ['tex','bib','csl','zip','docx','pdf'] | [], figures: n, mode: 'final' | 'draft', reasons: [...],
  // templates: [{id, name, license, formats, default}], official_templates: [{id, name, official_url}]}`;
  // `figures` son las imágenes que el .tex suelto referencia y no entrega (el .zip sí las lleva).
  exports: (id) => api.get(`/api/v1/articles/${id}/exports`).then(r => r.data),

  // Descarga `kind` = tex | bib | pdf | zip | csl | docx. `params` lo arma `downloadParams()` (exportMenu.js):
  // `draft: true` pide el BORRADOR con marca de agua (SPEC-039 / AC4; `exports()` dice en `mode` si
  // hace falta) y `template` elige plantilla (solo .tex/.zip/.pdf). Va por axios y no por un <a href>:
  // el endpoint pide Bearer y `X-Project-Id`, que el cliente adjunta solo. El nombre sale de
  // Content-Disposition. Devuelve los avisos de las cabeceras (figuras del .docx y referencias
  // omitidas) para que la UI los muestre tras la descarga.
  // Con `responseType: 'blob'` un error llega como Blob: se reabre como JSON para que el
  // motivo del servidor (p. ej. «motor TeX no instalado», fallo de compilación del .pdf) llegue a
  // `classifyDownloadError`. El .pdf se compila al pedirlo y puede tardar: no hay almacenado.
  downloadExport: async (id, kind, params = {}) => {
    const path = exportPath(id, kind);
    if (!path) throw new Error(`Formato de exportación desconocido: ${kind}`);
    let r;
    try {
      r = await api.get(path, { responseType: 'blob', params: Object.keys(params).length ? params : undefined });
    } catch (err) {
      const data = err?.response?.data;
      if (data instanceof Blob) {
        try { err.response.data = JSON.parse(await data.text()); } catch { /* mejor-esfuerzo: sin cuerpo legible se relanza el error original */ }
      }
      throw err;
    }
    const match = /filename="([^"]+)"/.exec(r.headers['content-disposition'] || '');
    const url = URL.createObjectURL(r.data);
    const a = document.createElement('a');
    a.href = url;
    a.download = match ? match[1] : fallbackFilename(kind);
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
    return downloadNotices(r.headers);
  },

  // Render the paper layout for *unsaved* edits. Persists nothing; the server
  // uses the same layout function as the published paper, so preview == PDF.
  previewPaper: (id, payload) =>
    api.post(`/api/v1/articles/${id}/preview`, payload, { responseType: 'text' }).then(r => r.data),

  // El PDF compilado de lo que se está editando, sin guardar
  previewPdf: (id, payload) =>
    api.post(`/api/v1/articles/${id}/preview.pdf`, payload, { responseType: 'blob' }).then(r => r.data),

  // Upload a figure for the article; returns {id, ref, markdown} to paste in the body
  uploadAsset: (id, file) => {
    const form = new FormData();
    form.append('file', file);
    return api.post(`/api/v1/articles/${id}/assets`, form).then(r => r.data);
  },
};
