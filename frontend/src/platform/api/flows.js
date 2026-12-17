import api from './client';

export const flowsApi = {
  list: (params = {}) => api.get('/api/v1/flows', { params }).then(r => r.data),
  get: (id) => api.get(`/api/v1/flows/${id}`).then(r => r.data),
  create: (data) => api.post('/api/v1/flows', data).then(r => r.data),
  update: (id, data) => api.put(`/api/v1/flows/${id}`, data).then(r => r.data),
  rules: () => api.get('/api/v1/flows/rules').then(r => r.data),
  // Tipos de paper que declara el proyecto activo (SPEC-046 / T34.5); `types: []` si no declara.
  paperTypes: () => api.get('/api/v1/flows/paper-types').then(r => r.data),
  delete: (id) => api.delete(`/api/v1/flows/${id}`).then(r => r.data),
};
