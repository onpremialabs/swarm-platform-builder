# Tarea #833 — El Flow Designer recuerda la última ejecución

## 2026-12-13 — Completada ✅

- **Rama:** `fix/833-recordar-ejecucion` (desde `origin/develop`)
- **PR:** #836 → `develop` (`Closes #833`)
- **Spec/ADR:** sin cambios de contrato

### Dónde estaba el problema
El diálogo «Ejecutar pipeline» guardaba los campos solo en memoria: al navegar o recargar se perdían.

### Qué se hizo y por qué
Título, enfoque, palabras clave y esquema se guardan en el navegador por usuario y proyecto
(`platform/lastRun.js`). La selección de documentos no se recuerda porque restringe las fuentes.
