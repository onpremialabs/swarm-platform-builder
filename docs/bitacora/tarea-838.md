# Tarea #838 — El Publicador parecía colgado mientras juzgaba las citas

- **Fecha:** 2026-12-13
- **Rama:** `fix/progreso-juez-citas`

## Qué pasaba
Con 49 citas el Publicador estuvo unos 4 minutos sin emitir eventos. El juez revisa las citas
una a una y pedía `keep_alive=0` en cada una, así que Ollama descargaba y recargaba el modelo.

## Qué se hizo
- `publication_gate/citation_judge.py`: aviso de avance opcional; el modelo se retiene 120 s
  entre citas y la última lo descarga.
- `publication_gate/service.py` y `adapters/publicador.py`: el avance sale como evento del flujo.
- Test en `backend/tests/test_juez_progreso.py`.

## Límites
No se ha medido cuánto baja el tiempo total. Si la evaluación se corta a mitad, Ollama descarga
el modelo a los 120 s.
