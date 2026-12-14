# Tarea 795 — Plantillas y perfiles en BD resueltos por proyecto

- **Fecha:** 2026-12-10
- **Issue:** #795 (T33.4, épica #791, SPEC-045)
- **Rama:** feat/795-plantillas-en-bd
- **PR:** https://github.com/onpremialabs/swarm-platform-builder/pull/814

## Qué se hizo

- Tabla `project_templates` (migración `0019`): plantilla y perfiles de un proyecto generado,
  uno por proyecto, con la versión del esquema y la del catálogo.
- Tipo de proyecto `generated`. No se puede crear por la API: lo creará el compilador (#797)
  con `generated.save_template`.
- `app/platform/projects/generated.py`: lee la fila, la valida con el mismo cargador que las
  plantillas empaquetadas y le da el slug `db:<project_id>`.
- `resolution.slug_for_project`: un proyecto generado nunca cae en Publicaciones. Sin plantilla
  utilizable lanza `GeneratedTemplateError`, que la API responde como 409.
- Ámbito de proyecto (`generated.scope`): durante la ejecución, la comprobación de modelos y el
  juez de citas, solo se ven los agentes y perfiles de ese proyecto.

## Por qué así

El registro de agentes es global y por nombre, y los perfiles se buscaban por nombre en todos
los proyectos. Un proyecto generado con un `redactor` habría ejecutado el de Publicaciones, y
registrar el suyo habría pisado el de todos. Un ámbito por contexto de ejecución lo resuelve sin
pasar el proyecto a cada una de las llamadas que ya existen.

Los `entrypoint` de una plantilla guardada se comprueban contra el catálogo: una fila alterada
en la base no puede hacer que se ejecute otra función.

En un perfil generado, el cuerpo del `.agent.md` son las instrucciones del agente. En los
proyectos empaquetados nada cambia.

## Verificación

- `tests/test_generated_project_resolution.py`: ejecución real del orquestador (con el modelo
  simulado) sobre dos proyectos con un `redactor` cada uno; plantilla ausente o rota; nombres y
  funciones no permitidos.
- Migraciones, retención, plantillas y agentes genéricos: en verde.
- La migración se aplicó a la base local al recargar el backend.

## Sin verificar

- No hay todavía forma de crear un proyecto generado desde la interfaz (#797–#799), así que no
  se ha ejecutado ninguno con un modelo real.
- La migración no se ha probado contra Postgres.
- El planificador (propuesta y conversación de contexto) resuelve los modelos de sus agentes
  fuera del ámbito del proyecto.
- Una plantilla guardada no admite ficheros propios de exportación (`output.templates` con
  preámbulo): solo la plantilla `generic`. Lo tendrá que contemplar el compilador (#797).
