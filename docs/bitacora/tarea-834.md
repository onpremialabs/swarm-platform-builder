# Tarea #834 — Búsqueda de fuentes en español e inglés

## 2026-12-13 — Completada ✅

- **Rama:** `fix/834-busqueda-bilingue` (desde `origin/develop`)
- **PR:** #835 → `develop` (`Closes #834`)
- **Spec/ADR:** SPEC-034 (nota en AC18)

### Dónde estaba el problema
El Investigador buscaba solo en el idioma del título y el enfoque. Con la propuesta en español y tres
artículos en inglés, todos los fragmentos recuperados eran del documento en español (1/3 fuentes).

### Qué se hizo y por qué
La llamada que ya propone las sub-preguntas devuelve también su traducción; se busca con las dos y
se fusiona. No añade llamadas al modelo. Tope de salida de esa llamada: 512 → 1024.

### Verificación
- 993 tests de investigador/sub-preguntas en verde (7 errores de `vite` por faltar `node_modules` en
  la copia de trabajo).
- Con `qwen3.5:9b` y la biblioteca real: solo en español, 1 documento; bilingüe, 4.
