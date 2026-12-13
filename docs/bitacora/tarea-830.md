# Tarea #830 — El resumen salía como sección 1 del PDF

## 2026-12-13 — Completada ✅

- **Rama:** `fix/830-resumen-con-parentesis` (desde `origin/develop`)
- **PR:** #832 → `develop` (`Closes #830`)
- **Spec/ADR:** SPEC-044 (exportador LaTeX), sin cambios de contrato

### Dónde estaba el problema
`paper_latex.py`, `_ABSTRACT_HEAD`: solo reconocía «Resumen», «Abstract» o «Resumo» a secas. El
Redactor escribe `## Resumen (Abstract)`, que salía numerado y en el índice.

### Qué se hizo y por qué
Se admite un segundo nombre entre paréntesis o tras `/`. El `.docx` usa la misma función.

### Verificación
Tests de exportación (LaTeX, PDF, DOCX).
