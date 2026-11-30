import api from './client';
import { agentsApi } from './agents';
import { composeTrace } from '../planModel';

const base = (articleId) => `/api/v1/agents/${articleId}`;

// Contratos de SPEC-043 (T31.4, T31.5, T31.9). El 404 de `getPlan` significa «aún no hay plan».
export const plansApi = {
  contextTurn: (articleId, message, restart = false) =>
    api.post(`${base(articleId)}/context/turns`, { message, restart }).then((r) => r.data),

  propose: (articleId, body = {}) =>
    api.post(`${base(articleId)}/plan`, body).then((r) => r.data),

  getPlan: (articleId) =>
    api.get(`${base(articleId)}/plan`).then((r) => r.data).catch((err) => {
      if (err?.response?.status === 404) return null;
      throw err;
    }),

  edit: (articleId, planId, payload) =>
    api.put(`${base(articleId)}/plan/${planId}`, payload).then((r) => r.data),

  approve: (articleId, planId) =>
    api.post(`${base(articleId)}/plan/${planId}/approve`).then((r) => r.data),

  getPlanExplain: (articleId) =>
    api.get(`${base(articleId)}/plan/explain`).then((r) => r.data),

  // Traza unificada por composición: plan + ejecución. La ejecución puede no existir.
  getTrace: async (articleId) => {
    const [planTrace, runTrace] = await Promise.all([
      plansApi.getPlanExplain(articleId),
      agentsApi.getExplain(articleId, 'last').catch(() => null),
    ]);
    return { title: planTrace?.title, steps: composeTrace(planTrace, runTrace), planTrace, runTrace };
  },
};
