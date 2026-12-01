# Tarea #700 — Bloque output: en template.yaml validado al cargar el proyecto

## 2026-12-01 06:32 — Completada ✅

- **Rama:** `feat/700-bloque-output-plantilla`
- **PR:** ver PR de la rama → `develop`
- **Spec/ADR:** SPEC-044 (AC12, §4 «Parte B → Configuración», Clarifications 2026-11-30)
- **Dependencias:** ninguna

### Dónde estaba el problema
`template.yaml` no tenía bloque de exportación: el loader (`platform/projects/loader.py`) ignoraba
cualquier clave `output:` y nada validaba formatos ni plantilla, así que un error solo habría
aparecido al exportar.

### Qué se hizo y por qué
- `backend/app/platform/projects/output.py` (nuevo): `OutputConfig`, `OutputConfigError`,
  `parse_output`, mismo patrón que `planner/config.py`. Formatos `html` y `latex`; `pdf` reservado
  con mensaje «aún no está disponible»; `template` solo `generic`; clave desconocida, tipo erróneo
  o lista vacía fallan. Ubicado junto al cargador y no con el renderizador LaTeX (T32.4) para no
  acoplar la validación a él ni chocar con ese alcance.
- `loader.py`: `ProjectPackage.output` y `_salida()` que convierte `OutputConfigError` en
  `TemplateError`. Sin bloque: `formats=("html",)`, `template="generic"` (comportamiento actual).
  El cargador no rechaza claves de primer nivel, así que `output` no requirió más cambios.
- `backend/projects/alejandria-magazine/template.yaml`: `output: {formats: [html, latex], template: generic}`.
- `README.md`: menciona el bloque junto a la validación de `template.yaml`.
- `backend/tests/test_project_output_block.py`: casos de la lista del DoD.

### Definition of Done
- [x] **AC12** — bloque `output:` validado al cargar; valor desconocido falla al cargar (`TemplateError`); `pdf` reservado falla al cargar con mensaje de no disponible. Cubierto por `test_project_output_block.py`.

### Verificación
- `DEBUG=true SECRET_KEY=ci-secret-not-for-prod python -m pytest -q tests/test_project_output_block.py tests/test_project_template.py` → 42 passed.
- Suite backend completa → 2314 passed, 38 skipped (excluido `test_no_tracked_databases`, fallo ajeno de Windows, WinError 32).

### Fuera de alcance / notas
Renderizador, endpoints y UI (T32.4, T32.7, T32.8). T32.7 (#702) lee `ProjectPackage.output`.
