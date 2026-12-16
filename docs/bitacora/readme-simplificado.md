# README simplificado

## 2026-12-16 — Completado

- **Rama:** `docs/readme-simplificado`
- **Qué:** el README pasa de 1 264 líneas a una portada: qué es, arranque rápido, tests y enlaces.
- **Por qué:** pedido del autor del repositorio; el detalle costaba de encontrar y de mantener.
- **Dónde:** el detalle se movió a `docs/guide/` (`pipeline.md` y `development.md` nuevos;
  `installation.md`, `configuration.md`, `rag.md`, `stack.md`) y a `docs/api/endpoints.md`, donde
  sustituye a versiones desactualizadas. `CLAUDE.md` apunta a las páginas nuevas.
- **Corregido de paso:** `dev-local.sh` no crea las cuentas de prueba (no fija `ENABLE_DEV_SEED`);
  el README anterior no lo decía.
