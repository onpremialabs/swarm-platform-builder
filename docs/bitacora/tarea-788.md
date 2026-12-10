# Tarea #788 — El resultado de un flujo con agentes propios no se guardaba

- **Fecha:** 2026-12-10
- **Issue:** [#788](https://github.com/onpremialabs/swarm-platform-builder/issues/788)
- **Rama:** `fix/788-guardar-resultado` → `develop`
- **PR:** https://github.com/onpremialabs/swarm-platform-builder/pull/789

## Qué se hizo

Al completar un flujo cuyo último agente (sin contar revisores) es genérico, su salida pasa
a ser el cuerpo del artículo y la maquetación guardada se vacía para regenerarse. Igual si
el flujo se detiene para revisión humana.

Solo se escribe sobre un borrador: en un artículo en revisión o publicado cambiaría el texto
sin pasar por la compuerta, así que no se toca y se avisa en el log de la ejecución.

## Por qué

Solo el Publicador guardaba texto: un flujo con agentes propios completaba y su resultado
quedaba únicamente en la traza.

## Dónde

- `backend/app/modules/agents/application/use_cases.py`: `_generic_result`,
  `_save_generic_result`, `_write_body`; llamadas desde `Orchestrator.run` y
  `_halt_for_human_review`.
- `backend/tests/test_generic_result_saved.py` (nuevo).

## Verificación

- Contra el backend local con `qwen2.5:7b-instruct`: dos agentes creados por la API; al
  terminar, el cuerpo del artículo era la salida del segundo y seguía en borrador.
- La revisión humana y el caso de artículo no borrador, solo con pruebas.
- No se probó pulsando en el navegador.
- Suite completa en Windows: 2923 pasan, 39 saltadas, 2 fallan y ya fallaban antes
  (`test_la_logica_del_aviso_de_autoaprobacion_con_node`,
  `test_a_fresh_dev_database_is_created_and_migrated`).

## Pendiente (no incluido)

- El texto anterior del artículo se reemplaza y no se conserva. Un agente cuya salida no sea
  el documento (p. ej. uno que solo propone un título) conviene que no vaya el último.
- Un Formateador o Publicador colocado detrás de un agente propio sigue sin recibir su
  salida.
