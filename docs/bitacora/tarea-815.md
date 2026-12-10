# Tarea 815 — La compuerta explica cada cita dudosa

- **Fecha:** 2026-12-10
- **Issue:** #815
- **Rama:** fix/815-citas-explicadas
- **PR:** https://github.com/onpremialabs/swarm-platform-builder/pull/817

## Qué se hizo

`gate.js` traduce los códigos del criterio de citas (`low_overlap`, `judge_partial`, etc.) a una
frase que nombra la cita, en español e inglés. Un test falla si `citation_support.py` emite un
código sin texto.

## Por qué

El panel mostraba los códigos internos, sin decir qué cita era ni qué pasaba.

## Verificación

- En el navegador, sobre un artículo con 6 citas dudosas, en español y en inglés.
- `npm run build`, `npm run build:public`, `check_i18n.py` y los tests de la compuerta en verde
  (salvo el fallo conocido de Windows en `gate.test.mjs`).

## Sin verificar

- La explicación del revisor de citas (`rationale`) no se muestra: el modelo la escribe en un
  solo idioma.
