# Tarea #757 — El administrador puede aprobar y publicar su propio artículo; el resto de roles sigue sin poder

## 2026-12-09 — Completada ✅

- **Rama:** `feat/757-admin-autoaprobacion`
- **PR:** ver la PR con `Closes #757` → `develop`
- **Spec/ADR:** SPEC-032 AC8 / AC18, ADR-0013 (decisión 5)
- **Dependencias:** ninguna

### Dónde estaba el problema
`approval_denial` (`backend/app/platform/publication_gate/approval.py`) solo conocía un interruptor
"todos o nadie" (`allow_self_approval`), que no distingue el rol.

### Qué se hizo y por qué
- `approval_config.py`: clave `admin_self_approval` (booleano, `false` por defecto) validada al cargar la
  plantilla igual que `allow_self_approval`; no booleano o clave desconocida es `TemplateError`.
- `approval.py`: `approval_denial` recibe `admin_self_approval` y levanta el 403 `owner_cannot_approve` solo
  si `role == "admin"`; para otros roles sigue vigente. Compuerta y 409 intactos.
- `routers/articles.py`: `_publish_through_the_gate` (común a `approve` y `publish`) pasa la opción en sus dos
  llamadas a `approval_denial`. `self_approved` ya se registraba por `autor == quien aprueba`.
- `projects/paper-cientifico/template.yaml`: `admin_self_approval: true`. `alejandria-magazine` no cambia.
- SPEC-032 (AC8 y AC18) y ADR-0013 (decisión 5): documentan la excepción por rol.
- `tests/test_admin_self_approval.py`: validación y las cuatro combinaciones, por `/approve` y `/publish`.

### Definition of Done
- [x] `approval.admin_self_approval` soportado y validado, `false` por defecto — `parse_approval` + tests.
- [x] Admin autor con la opción: pasa el 403 en `/approve` y `/publish`; siguen los 409 de compuerta — tests.
- [x] Redactor/revisor asignado autor con la opción activa: 403 — test.
- [x] Opción desactivada: admin autor recibe 403 — test.
- [x] Registro `self_approved=true` (test); el aviso del frontend (#727) depende de `self_approved` del
  informe, sin cambios de UI.
- [x] Spec/ADR actualizados.
- [x] Tests de las cuatro combinaciones.

### Verificación
- `python -m pytest -q tests/test_admin_self_approval.py tests/test_project_self_approval.py tests/test_approval.py tests/test_can_publish.py` → 157 passed.
- `python -m pytest -q tests/test_project_template.py tests/test_paper_cientifico*.py` → 48 passed.
- `python scripts/validate_specs.py` → OK.

### Fuera de alcance / notas
- No se ejecutó la suite completa ni se tocó el frontend (no se corrió `npm run build`).
- El aviso de #727 no se probó visualmente con un admin autor; se apoya en `self_approved` ya existente.
