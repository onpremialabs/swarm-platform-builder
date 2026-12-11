// Edición de un diseño de proyecto antes de aprobarlo (SPEC-045 / T33.8 / AC12).
//
// Funciones puras: reciben un diseño y devuelven otro. Aquí no se decide qué es
// válido; eso lo dice el backend, que revalida el diseño entero tras cada cambio.

const withAgents = (design, agents) => ({ ...design, agents });

export function updateAgent(design, index, patch) {
  return withAgents(design, design.agents.map((a, i) => (i === index ? { ...a, ...patch } : a)));
}

export function removeAgent(design, index) {
  return withAgents(design, design.agents.filter((_, i) => i !== index));
}

/** Sube (`delta` -1) o baja (+1) un agente. En un extremo no cambia nada. */
export function moveAgent(design, index, delta) {
  const target = index + delta;
  if (target < 0 || target >= design.agents.length) return design;
  const agents = [...design.agents];
  [agents[index], agents[target]] = [agents[target], agents[index]];
  return withAgents(design, agents);
}

export function removeControl(design, id) {
  return { ...design, controls: design.controls.filter((c) => c.id !== id) };
}

/**
 * Los controles que se enseñan: los del diseño y, si alguno obligatorio se ha
 * caído, también ese. `required` es el mapa `{id: motivo}` de la validación.
 */
export function controlRows(design, required = {}) {
  const present = new Set(design.controls.map((c) => c.id));
  return [
    ...design.controls.map((c) => ({
      id: c.id, params: c.params || {}, locked: c.id in required, reason: required[c.id] || null,
    })),
    ...Object.keys(required)
      .filter((id) => !present.has(id))
      .map((id) => ({ id, params: {}, locked: true, reason: required[id], missing: true })),
  ];
}

/** El bucle de revisión del diseño, o `null` si no tiene. */
export function reviewLoop(design) {
  const params = design.controls.find((c) => c.id === 'review_loop')?.params;
  return params?.threshold ? { threshold: params.threshold, maxLoops: params.max_loops } : null;
}
