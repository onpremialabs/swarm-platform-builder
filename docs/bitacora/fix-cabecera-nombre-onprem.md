# Bitácora — La cabecera toma el nombre de la plataforma del catálogo

- **Fecha:** 2026-12-14
- **Rama:** `fix/cabecera-nombre-onprem`

## Qué

- El selector de proyectos y el menú lateral usan `auth.brandLine1` / `auth.brandLine2` en vez del
  nombre escrito en el JSX.
- El menú lateral muestra el nombre en dos líneas, con letra algo menor, para que quepa.
- «Publicaciones» deja de aparecer en el modal de proyecto nuevo (antes salía deshabilitado).

## Por qué

Cambios que estaban sin confirmar en la copia local; se reaplican sobre el renombrado de #869.
