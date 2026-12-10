# Tarea 816 — Se quita la pantalla «Plan de redacción»

- **Fecha:** 2026-12-10
- **Issue:** #816
- **Rama:** chore/816-quitar-plan-redaccion
- **PR:** https://github.com/onpremialabs/swarm-platform-builder/pull/818

## Qué se hizo

- Borrados la pantalla, su lógica, su cliente de API, sus rutas, sus textos y
  `test_plan_screen.py`.
- Quitado el enlace del diálogo «Ejecutar pipeline» y el lanzamiento por plan en la ejecución.
- SPEC-043 indica que ya no tiene pantalla.

## Por qué

Lo pidió quien usa la plataforma: no aportaba. El pipeline se lanza desde el artículo.

## Verificación

- `npm run build`, `npm run build:public`, `check_i18n.py`, validación de specs y los tests que
  leen el frontend.
- En el navegador: el diálogo de ejecución se abre sin el enlace.

## Sin verificar / pendiente

- La API del planificador (`/context/turns`, `/plan`) se conserva y ya no la usa la interfaz.
  Retirarla sería otra tarea.
- No se lanzó un pipeline completo tras el cambio.
