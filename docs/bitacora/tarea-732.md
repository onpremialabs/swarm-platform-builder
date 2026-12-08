# Tarea #732 — El pipeline del paper falla recién instalado por modelos Ollama sin descargar

## 2026-12-08 17:55 — Completada

- **Rama:** `fix/732-modelos-ollama-ausentes`
- **PR:** `Closes #732` -> `develop`
- **Spec/ADR:** SPEC-023 (cascada de modelos), SPEC-035 (juez de citas); sin cambios en ellas
- **Dependencias:** ninguna

### Dónde estaba el problema
Los perfiles `.agent.md` fijan un modelo por agente, que gana sobre `OLLAMA_MODEL`.
`POST /agents/{id}/run` (`routers/agents.py`) no comprobaba que existiera: el fallo
aparecía a mitad del pipeline como un 404 de Ollama.

### Qué se hizo y por qué
Se eligió comprobar y rechazar, no sustituir el modelo: un reemplazo cambia el
resultado sin que nadie lo haya elegido.

- `platform/model_preflight.py` (nuevo): consulta `/api/tags` y compara con el modelo
  que resolvería cada agente de la secuencia que usa LLM. Solo con Ollama.
- `routers/agents.py`: comprobación antes de lanzar, con la precedencia real (plan,
  cliente, perfil en BD). Si falta un modelo: 409 `missing_models`; con plan aprobado,
  409 con la regla `missing_models`, que la pantalla del plan ya muestra, y queda como
  lanzamiento denegado. El reinicio de «requiere revisión humana» pasa después de la
  comprobación, para que un lanzamiento rechazado no toque el artículo.
- Juez de citas: si falta solo su modelo, se lanza con aviso (`warnings`), porque el
  pipeline termina y las citas quedan `judge_unavailable`.
- Ollama sin respuesta: no bloquea; devuelve un aviso.
- `ExecutionPage.jsx` y `TraceabilityPage.jsx`: muestran el mensaje y los avisos.
- `README.md`: modelos que hay que descargar, con `llama3.1:8b`.
- `tests/conftest.py`: los tests no preguntan a un Ollama real.

### Definition of Done
- [x] Se comprueba antes de ejecutar y se dice cuáles faltan.
- [x] Incluye el juez de citas (aviso, no bloqueo).
- [x] Documentado qué modelos descargar (README, con test que lo compara con los perfiles).

### Verificación
- `python -m pytest -q` (backend) -> 2739 passed, 40 skipped, 2 failed:
  `test_no_tracked_databases` (WinError 32, conocido) y
  `test_frontend_gate::...autoaprobacion_con_node` (`gate.test.mjs` busca `\n}\n` y el
  checkout de Windows trae CRLF; fichero no tocado aquí).
- `tests/test_model_preflight.py` -> 7 passed.
- `npm run build`, `npm run build:public`, `scripts/check_i18n.py` -> correctos.
- `check_models` contra el Ollama local (sin ninguno de los modelos de los perfiles)
  -> lista `gemma2:2b`, `llama3.2:3b`, `llama3.2:1b` y avisa de `llama3.1:8b`.

### Fuera de alcance / notas
- No se probó la interfaz en navegador.
- La comprobación cubre el lanzamiento del pipeline; no el planificador, el agente de
  contexto, las sugerencias de IA ni la reevaluación manual de la compuerta. Tampoco el
  modelo de embeddings.
- Observado y no corregido: `publicador.py` llama a `evaluate_and_store` sin
  `agent_settings`, así que la independencia juez/Redactor se compara con el modelo del
  perfil, no con el que se usó en la ejecución. Merece issue propio.
