# Tarea #807 — Acciones del artículo: Vista previa, Trazabilidad y Pipeline

- **Fecha:** 2026-12-10
- **Issue:** [#807](https://github.com/onpremialabs/swarm-platform-builder/issues/807)
- **Rama:** `fix/acciones-del-articulo` → `develop`
- **PR:** https://github.com/onpremialabs/swarm-platform-builder/pull/808

## Qué se hizo

En `frontend/src/projects/alejandria-magazine/pages/ArticleDetailPage.jsx`:

- «Acciones» queda con tres botones: **Vista previa** (la pantalla de maquetación con vista en
  vivo), **Ver trazabilidad** y **Pipeline**.
- «Pipeline» muestra los agentes en orden, con el estado de la última ejecución de cada uno,
  y permite elegir cuáles repetir. El enlace a «Plan de redacción» pasó dentro.
- Se quitó el panel «Metadatos del paper» y sus textos.

## Por qué

Pedido de la persona que usa la plataforma: había demasiadas opciones y el panel de metadatos
sobraba.

## Consecuencias

- Los **autores** ya no se pueden editar desde la interfaz (el resumen sí, en Vista previa).
  La API no cambia.
- «Ver maquetación» (`/articles/:id/paper`) ya no tiene botón en esta pantalla.

## Verificación

- `npm run build` y `npm run build:public` pasan; `scripts/check_i18n.py` en verde.
- Pruebas del backend que leen el frontend: 302 pasan, 23 se saltan y 1 falla, conocida en
  Windows (`test_la_logica_del_aviso_de_autoaprobacion_con_node`).
- No se comprobó en un navegador de forma automatizada.
