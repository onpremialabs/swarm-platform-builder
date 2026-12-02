# Tarea #642 — T20.17 Autoaprobación por proyecto (`approval.allow_self_approval`)

## 2026-12-02 13:05 — Completada

- **Rama:** `feat/642-autoaprobacion-por-proyecto`
- **PR:** ver la PR de esta rama → `develop` (`Closes #642`)
- **Spec/ADR:** SPEC-032 (AC18, AC8, T20.17) · ADR-0013 (decisión 5)
- **Dependencias:** #442 (cerrada)

### Qué se hizo y por qué
ADR-0013 deja la regla «nadie se aprueba a sí mismo» como valor por defecto y permite que un proyecto trabajado en solitario la levante en su plantilla. Se hizo sin tocar nada más del camino de aprobación.
- `platform/publication_gate/approval_config.py` (nuevo): `parse_approval` valida el bloque `approval:`. Solo `allow_self_approval`, booleano estricto (`"false"` entre comillas o `1` fallan, porque una cadena es verdadera en Python); clave desconocida falla. Ausente → `false`.
- `platform/projects/loader.py`: `ProjectPackage.approval`; el error se eleva como `TemplateError` **al cargar**.
- `routers/articles.py` (`_publish_through_the_gate`, común a `approve` y `publish`): resuelve la plantilla **del proyecto del artículo** (`slug_for_article`, no `package()` sin slug) y pasa a `approval_denial` `PUBLICATION_ALLOW_SELF_APPROVAL or approval.allow_self_approval`. `approval_denial` no cambió: el parámetro solo afecta al 403 del propietario; el revisor/admin, los 409 (sin autor responsable, sin informe, texto cambiado, bloqueantes), `can_publish` y `requires_human_review` siguen igual. Al aprobar se fija `article.self_approved = (autor == quien aprueba)`; entra en el registro de auditoría `article.approved`.
- `models/article.py` + migración `alembic/versions/0017_article_self_approved.py`: columna `articles.self_approved` (bool, NOT NULL, default false). Por Alembic; `test_migrations` verifica que coincide con `create_all`.
- `adapters/publicador.py`: al invalidar la aprobación por texto nuevo también se reinicia `self_approved`.
- Informe: `GET /articles/{id}/gate-report` añade `self_approved: true` y `notice` («Aprobado por quien lanzó el pipeline: sin revisión independiente») mientras la aprobación vigente sea de ese tipo. El informe guardado en BD no se toca (es previo a la aprobación y está atado a la huella del texto).
- `projects/paper-cientifico/template.yaml`: bloque `approval:` documentado con `allow_self_approval: false` (explícito, sin cambio de comportamiento). El valor lo fija la plantilla, no hay endpoint ni campo por artículo.
- Docs: SPEC-032 AC18 con nota de implementación.
- Tests: `tests/test_project_self_approval.py` (nuevo).

### Definition of Done (AC18)
- [x] Con `approval.allow_self_approval: true`, quien lanzó el pipeline aprueba — `test_con_declaracion_el_propietario_aprueba_y_queda_registrado`.
- [x] Sin relajar el resto (Revisor/asignación, compuerta, 409 por texto cambiado, bloqueantes, sin informe, autor responsable) — `test_con_declaracion_no_se_relaja_nada_mas` (4 casos) y `test_con_declaracion_un_tercero_ajeno_sigue_con_403`.
- [x] Registro con `self_approved=true` y el informe lo dice — `articles.self_approved`, auditoría, `test_el_informe_dice_sin_revision_independiente`; una aprobación de otra persona queda en `false`.
- [x] Por defecto `false` y rige el 403 de AC8 — `test_sin_declaracion_rige_el_403`, `test_las_plantillas_actuales_no_autoaprueban`.
- [x] Valor validado al cargar la plantilla y no cambiable por artículo — `test_valores_rotos_fallan_al_cargar`, `test_la_plantilla_con_un_valor_roto_no_carga`; sin superficie de API.
- [x] `PUBLICATION_ALLOW_SELF_APPROVAL` (solo `DEBUG`) sin cambios — `test_approval.py` en verde sin modificar.

### Verificación
- `DEBUG=true SECRET_KEY=ci-secret-not-for-prod python -m pytest -q tests/test_project_self_approval.py tests/test_approval.py tests/test_migrations.py` → 51 passed.
- Suite completa `DEBUG=true SECRET_KEY=ci-secret-not-for-prod python -m pytest -q` → 2727 passed, 40 skipped, 2 failed. Un fallo era el test estructural `test_los_cuatro_sitios_de_la_compuerta...` (esperaba 4 lecturas `package(...).gate` y mi refactor dejaba 3): corregido restaurando la forma original; reejecutado con `test_project_self_approval` y `test_approval` → 52 passed. El otro, `test_no_tracked_databases::test_a_fresh_dev_database_is_created_and_migrated`, falla igual sin mis cambios (bloqueo de `dev.db` en Windows, ya documentado en #573/#713).
- `python scripts/validate_specs.py` → OK.
- Frontend no tocado (`gate-report` solo gana campos opcionales); sin `npm run build`.

### Notas
- La UI no muestra aún el aviso `notice` del informe; el dato ya viaja en la API (seguimiento de frontend).
- Con el interruptor global de desarrollo la aprobación propia también queda `self_approved=true`.
