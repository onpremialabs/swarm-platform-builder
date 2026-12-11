import api from './client';

const BASE = '/api/v1/project-designs';

export const projectDesignsApi = {
  /** Qué puede ofrecer la interfaz a esta persona. */
  features: () => api.get('/api/v1/config/features').then(r => r.data),

  open: (description) => api.post(BASE, { description }).then(r => r.data),

  answer: (id, message, riskAnswers) =>
    api.post(`${BASE}/${id}/turns`, { message, risk_answers: riskAnswers }).then(r => r.data),

  /** Revalida el diseño entero; solo se guarda si es válido (`saved`). */
  edit: (id, design) => api.patch(`${BASE}/${id}`, { design }).then(r => r.data),

  /** Crea el proyecto y lo devuelve. */
  approve: (id) => api.post(`${BASE}/${id}/approve`).then(r => r.data),
};
