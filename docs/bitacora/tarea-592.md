# Tarea #592 — Catálogos en inglés (T29.9)

- **Fecha:** 2026-12-10
- **Issue:** [#592](https://github.com/onpremialabs/swarm-platform-builder/issues/592)
- **Rama:** `feat/592-catalogos-ingles` → `develop`
- **PR:** https://github.com/onpremialabs/swarm-platform-builder/pull/809

## Qué se hizo

- Se tradujeron los dos `en.json` (builder y AlejandrIA Magazine). Lo que sigue igual que en
  español son nombres propios, siglas, unidades y términos que no cambian (`Ollama`, `DOI`,
  `Chunk size`).
- Las etapas «Compuerta», «Aprobación humana» y «Publicado», que estaban escritas en
  `gate.js`, pasan por el catálogo.
- Glosario es → en en `frontend/src/platform/i18n/README.md`.
- Test nuevo: falla si un `en.json` vuelve a tener texto en español.
- El banco del selector de idioma usa los catálogos reales, sin el prefijo `[en]`.

## Por qué

`en.json` era una copia de `es.json`: elegir «English» casi no cambiaba nada.

## Lo que sigue en español

Por eso esta tarea **no cierra #592**: el AC6 pide que cambie toda cadena visible.

- `projects/alejandria-magazine/gate.js`: explicaciones de la compuerta, siguiente paso y
  motivos por los que no se puede aprobar.
- Algunos mensajes de error de reserva en `store/*.js`, `platform/api/errors.js` y
  `platform/flowValidation.js`.
- Los mensajes que llegan del backend.

El control de literales de `scripts/check_i18n.py` solo mira `.jsx`, así que no los detecta.

## Verificación

- `npm run build` y `npm run build:public` pasan; `scripts/check_i18n.py` en verde.
- Pruebas del backend que leen el frontend: 304 pasan, 23 se saltan y 1 falla, conocida en
  Windows (`test_la_logica_del_aviso_de_autoaprobacion_con_node`).
- Los tests de navegador del selector de idioma pasan con Chromium.
- Captura del detalle de un artículo en la aplicación local, en inglés.
- La traducción **no la ha revisado una persona**; SPEC-041 pide esa revisión.
