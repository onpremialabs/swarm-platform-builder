# Tarea 821 — «Volver» en el historial de trazas regresa al artículo

- **Fecha:** 2026-12-10
- **Issue:** #821
- **Rama:** fix/821-volver-al-articulo
- **PR:** https://github.com/onpremialabs/swarm-platform-builder/pull/822

## Qué se hizo

«Ver trazabilidad» indica que se entra desde el artículo, y el historial muestra entonces
«Volver al artículo». En cualquier otro caso sigue volviendo a Trazabilidad. El origen se
conserva al cambiar de ejecución.

## Por qué

El enlace llevaba siempre al menú de Trazabilidad y se perdía el artículo en el que se estaba.

## Verificación

- En el navegador: desde el artículo vuelve al artículo; entrando por la dirección directa
  vuelve a Trazabilidad.
- `npm run build`, `npm run build:public` y `check_i18n.py` en verde.

## Sin verificar

- El cambio de ejecución en el desplegable no se probó en el navegador (el artículo de prueba
  tiene una sola).
- No hay test automático de la pantalla.
