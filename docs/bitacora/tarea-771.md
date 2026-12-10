# Tarea #771 — Con Ollama, el `system_prompt` se descarta

## 2026-12-10 — Completada ✅

- **Rama:** `fix/771-system-prompt-ollama` (desde `origin/develop`)
- **PR:** #772 → `develop` (`Closes #771`)
- **Spec/ADR:** SPEC-023 (dispatcher LLM), SPEC-035 (juez de citas); sin cambios de contrato
- **Dependencias:** ninguna

### Dónde estaba el problema
`backend/app/platform/llm.py`: `call_llm` y `call_llm_stream` aceptaban `system_prompt` y lo pasaban
a Anthropic y OpenAI, pero no a `_call_ollama` ni a `_call_ollama_stream`. El juez de citas respondía
en prosa, sin veredicto válido, y el planificador (`planner/propose.py`, `planner/context_agent.py`)
tampoco recibía sus instrucciones.

### Qué se hizo y por qué
- `llm.py`: los dos caminos de Ollama envían `system` en `/api/generate`. Sin `system_prompt` la
  petición no cambia.
- `citation_judge.agent.md`: el juez en Ollama pasa de `llama3.1:8b` a `qwen2.5:7b-instruct`
  (no razona, es distinto del modelo del Redactor y se probó contra Ollama).
- `README.md` y `tests/test_model_preflight.py`: el modelo nuevo del juez.
- `tests/test_ollama_system_prompt.py`: con y sin streaming, con y sin `system_prompt`.

### Verificación
- Juez real contra Ollama con `qwen2.5:7b-instruct`: afirmación sustentada → `supported`;
  afirmación contradicha → `unsupported`. Antes del arreglo, `None` en ambas.
- Suite completa (Windows): 2853 passed, 39 skipped, 2 failed: los conocidos `test_frontend_gate` (node/CRLF)
  y `test_no_tracked_databases` (WinError 32), en código que este cambio no toca.

### Notas
- Quien tenga solo `llama3.1:8b` descargado verá el aviso de que falta el modelo del juez.
- El planificador no se probó con un modelo real.
