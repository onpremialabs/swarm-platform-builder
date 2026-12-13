# Tarea #845 — Análisis de consistencia de SPEC-046

- **Fecha:** 2026-12-13
- **Rama:** `docs/spec-046-analisis`

## Qué se hizo
`/speckit-analyze` sobre SPEC-046: ningún hallazgo crítico, 5 altos, 7 medios y 1 bajo. Se
corrigieron en la spec (AC20–AC22 y T34.10 nuevos). La spec sigue en Draft. Solo documentación.

## Por qué
Antes de sembrar el backlog, la spec no decía de dónde sale el contenido propio del autor,
bloqueaba cifras escritas en la descripción o en las referencias, y dependía de #841, que no
cubre la subida de la propuesta.

## Decisiones
Aceptadas por quien lo pidió: la descripción y la lista confirmada cuentan como origen de cifras;
la subida de la propuesta entra como T34.10, enlazada con #841.

Añadidas al redactar, a revisar en la PR: origen de contenido por sección (`literature`,
`author`, resumen derivado); «Disponibilidad» sin datos dice «no declarada»; una sola propuesta
por artículo; el manuscrito declara el tipo; una sección sin cobertura no detiene el pipeline;
el extractor de cifras se comparte con #521 sin dependencia que bloquee.
