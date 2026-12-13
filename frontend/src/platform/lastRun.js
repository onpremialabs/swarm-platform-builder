// Lo escrito en «Ejecutar pipeline», por persona y proyecto (#833): sobrevive a navegar y recargar.
const clave = (userId, projectId) => `last-run:${userId}:${projectId}`;

const texto = (v) => (typeof v === 'string' ? v : '');

export function loadLastRun(userId, projectId, storage = globalThis.localStorage) {
  if (!userId || !projectId) return null;
  try {
    const d = JSON.parse(storage.getItem(clave(userId, projectId)));
    if (!d) return null;
    return {
      title: texto(d.title),
      description: texto(d.description),
      outline: texto(d.outline),
      keywords: Array.isArray(d.keywords) ? d.keywords.filter((k) => typeof k === 'string') : [],
    };
  } catch {
    return null; // almacenamiento bloqueado o dato corrupto: formulario vacío
  }
}

export function saveLastRun(userId, projectId, data, storage = globalThis.localStorage) {
  if (!userId || !projectId) return;
  try {
    storage.setItem(clave(userId, projectId), JSON.stringify(data));
  } catch { /* sin almacenamiento no se recuerda, pero se puede ejecutar */ }
}
