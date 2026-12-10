# Tarea 812 — Historial de trazas de un artículo de otro proyecto

- **Fecha:** 2026-12-10
- **Issue:** #812
- **Rama:** fix/812-trazas-otro-proyecto
- **PR:** https://github.com/onpremialabs/swarm-platform-builder/pull/813

## Qué se hizo

`ArticleTraceHistoryPage`: si el historial responde 404 y el artículo es de otro proyecto al
que la persona tiene acceso, la pantalla lo dice con el nombre del proyecto y ofrece un botón
para cambiar a él. En cualquier otro caso, el error de siempre. Dos claves nuevas en es/en.

## Por qué

La API responde 404 cuando el artículo no es del proyecto activo (aislamiento entre proyectos).
La pantalla lo mostraba como «No se pudo cargar el historial» y reintentar no servía. El
aislamiento no se toca: solo cambia lo que se le dice a la persona.

## Verificación

- En el navegador, con «AlejandrIA Magazine» activo y un artículo de «Paper científico»: sale el
  aviso, el botón cambia de proyecto y carga el historial. Un artículo inexistente muestra el
  error de siempre.
- `npm run build`, `npm run build:public` y `scripts/check_i18n.py` en verde.

## Sin verificar

- No hay test automático de la pantalla (el repo no tiene pruebas de componentes).
- El caso de una persona sin acceso al otro proyecto no se probó en el navegador.
