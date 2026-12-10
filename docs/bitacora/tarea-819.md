# Tarea 819 — Excepción temporal de `pip-audit` para `orjson`

- **Fecha:** 2026-12-10
- **Issue:** #819 (sigue abierto)
- **Rama:** sec/819-excepcion-orjson
- **PR:** https://github.com/onpremialabs/swarm-platform-builder/pull/820

## Qué se hizo

- La auditoría de dependencias ignora PYSEC-2026-4403, 4404, 4405 y 4406, con el motivo escrito
  en `.github/workflows/ci.yml`.
- `tests/test_orjson_unused.py` falla si `backend/app` o `backend/evals` empiezan a usar `orjson`.

## Por qué

No hay versión corregida: los cuatro avisos llegan hasta la 3.13.0, la última publicada, y la
auditoría fallaba en todas las PR. `orjson` entra por `langsmith` y `langgraph-sdk`. La
excepción la aprobó la persona responsable del proyecto el 2026-12-10.

## Verificación

- `pip-audit` con las excepciones sobre el lock: sin vulnerabilidades.
- `test_orjson_unused.py`, `test_supply_chain.py` y `test_jwt_algorithm_pinned.py` en verde.

## Riesgo que queda

`orjson` sigue instalado y se carga en memoria. No se ha encontrado una ruta que le pase datos
de usuario, pero no se ha auditado el código de las dos librerías que lo usan.

## Pendiente

Cuando haya versión corregida: actualizar el lock, quitar las cuatro excepciones y el test, y
cerrar #819.
