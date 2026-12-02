# Tarea #730 — Actualizar react-router: npm audit bloquea la CI de develop (4 avisos high)

## 2026-12-02 14:50 — Completada (pendiente de recorrido manual en navegador)

- **Rama:** `sec/730-actualizar-react-router`
- **PR:** ver PR con `Closes #730` → `develop`
- **Spec/ADR:** —
- **Dependencias:** ninguna

### Dónde estaba el problema
`frontend/package.json` pedía `react-router-dom ^6.22.3`, resuelto a 6.30.6 en el lock. `react-router` 6.0.0 – 7.18.2 tiene 4 avisos high (GHSA-wrjc-x8rr-h8h6, GHSA-7m2v-44vx-v55w, GHSA-x8j4-g9rr-8j87, GHSA-337j-9hxr-rhxg), sin corrección en la rama 6.x; la primera versión limpia es 7.18.7. Dependabot está desactivado, así que nadie lo subió.

### Qué se hizo y por qué
- `frontend/package.json`: `react-router-dom` `^6.22.3` → `^7.18.7`.
- `frontend/package-lock.json`: `react-router` y `react-router-dom` a 7.18.7 (npm install normal, sin `audit fix --force`).
- Salto de versión mayor revisado: el código solo usa la API declarativa (`BrowserRouter`, `Routes`, `Route`, `Navigate`, `Link`, `NavLink`, `Outlet`, `useNavigate`, `useLocation`, `useParams`, `useSearchParams`), todo importado de `react-router-dom`, que en v7 sigue reexportándolo. No hay `createBrowserRouter`, `redirect()`, `matchPath`, loaders/actions ni `future` flags. v7 exige Node >=20 y React >=18 (el repo usa React 18). No hizo falta tocar código fuente.

### Definition of Done
- [x] Subir react-router sin avisos, sin `--force` a ciegas — 7.18.7, cambio mayor analizado arriba.
- [x] Avisos sin versión corregida — todos tienen corrección en 7.18.7; no hay excepciones ni se toca el job.
- [x] `npm audit --omit=dev --audit-level=high` limpio, builds, tests node, `check_i18n.py` — ver Verificación.
- [ ] Recorrido manual de la navegación en navegador — NO realizado por el agente (sin navegador); pendiente de una persona.

### Verificación
- `npm audit --omit=dev --audit-level=high` → found 0 vulnerabilities (exit 0)
- `npm run build` → OK; `npm run build:public` → OK (solo aviso de tamaño de chunk previo)
- `node --test frontend/src/platform/planModel.test.mjs` → 8/8 pass
- `python scripts/check_i18n.py` → OK; `python scripts/validate_specs.py` → OK
- `DEBUG=true SECRET_KEY=ci-secret-not-for-prod python -m pytest -q` (backend) → 2728 passed, 40 skipped, 1 failed: `test_no_tracked_databases::test_a_fresh_dev_database_is_created_and_migrated` por WinError 32 (conocido en Windows, no deseleccionado; se reproduce aislado).
- pip-audit: no instalado en el entorno local (`No module named pip_audit`); no comprobado. El lock de Python no se tocó.

### Fuera de alcance / notas
Falta recorrer a mano rutas, redirecciones y rutas con parámetros en navegador (requisito del issue).
