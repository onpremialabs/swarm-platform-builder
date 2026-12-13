# Tarea #829 — Prompts del Revisor y del Redactor sin dominio fijo

## 2026-12-13 — Completada ✅

- **Rama:** `fix/829-prompts-sin-dominio-fijo` (desde `origin/develop`)
- **PR:** #831 → `develop` (`Closes #829`)
- **Spec/ADR:** sin cambios de contrato

### Dónde estaba el problema
`adapters/revisor.py` y las plantillas de corrección de `adapters/redactor.py` fijaban una identidad
(«experto en LLMOps y sistemas multi-agente», con un stack concreto). Un artículo sobre NumPy/SciPy
recibió 45/100 por no hablar de LangGraph ni Qdrant.

### Qué se hizo y por qué
- Fuera la identidad temática: el marco lo da lo que la persona escribe en cada ejecución.
- El Revisor recibe ahora título, palabras clave, enfoque y esquema (antes no le llegaban).
- La corrección del Redactor recibe título y palabras clave.
- Se mantienen las reglas técnicas fijas (JSON de revisión, citas `[F#]`): son contrato, no tema.
- `evals/model_benchmark/dataset.py` conserva el texto antiguo: es un dataset de comparación entre
  modelos y cambiarlo rompe la comparabilidad.
