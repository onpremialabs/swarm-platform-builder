# Checklist condensada de la verificación manual de #708

## 2026-12-02 — Completada ✅

- **Rama:** `docs/checklist-708`
- **PR:** la de esta rama → `develop` (sin issue: seguimiento de #708)
- **Qué se hizo:** se añade `docs/qa/checklist-708.md`, una checklist ordenada por dependencia
  (imagen y TeX → sandbox → compilación real → borradores → navegador) que condensa
  `docs/qa/recorrido-paper.md` y las secciones pendientes de #708.
- **Por qué:** el guion tiene 12 secciones y mezcla lo bloqueante con lo accesorio; la checklist
  deja claro qué hay que cerrar antes de activar `pdf` en `template.yaml`.
- **Incluye lo posterior al guion:** #720 (CORS, 9.13) y #721 (plantilla por proyecto; los
  artículos del paper pasan ahora por `in_review`).
- **Verificación:** solo documentación; no hay código ni tests afectados.
