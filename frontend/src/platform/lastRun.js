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
      // SPEC-046/T34.5: el tipo y la lista de componentes también se recuerdan. Si el proyecto ya
      // no declara ese tipo, el formulario cae en el por defecto (`selectedType`).
      paperType: texto(d.paperType),
      components: Array.isArray(d.components)
        ? d.components.filter((c) => c && typeof c.name === 'string')
          .map((c) => ({ name: c.name, status: c.status === 'implemented' ? 'implemented' : 'planned' }))
        : [],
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
