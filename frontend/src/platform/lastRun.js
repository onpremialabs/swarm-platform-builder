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
  // mejor-esfuerzo: almacenamiento bloqueado o dato corrupto; el formulario sale vacío
  } catch {
    return null;
  }
}

export function saveLastRun(userId, projectId, data, storage = globalThis.localStorage) {
  if (!userId || !projectId) return;
  try {
    storage.setItem(clave(userId, projectId), JSON.stringify(data));
  // mejor-esfuerzo: sin almacenamiento no se recuerda, pero se puede ejecutar
  } catch { /* nada que hacer */ }
}
