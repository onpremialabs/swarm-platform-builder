# Tarea #799 (T33.8) — Interfaz: generar automáticamente y revisar la propuesta antes de aprobar

## 2026-12-11 — Completada

- **Rama:** `feat/799-interfaz-generador`
- **PR:** [#827](https://github.com/onpremialabs/swarm-platform-builder/pull/827) → `develop`
- **Spec:** [SPEC-045](../specs/SPEC-045-project-agent-harness-generator.md)
- **Dependencias:** #798 (cerrada)

### Dónde estaba el problema

La API de diseños (#798) existía, pero no había forma de usarla desde la aplicación, ni de que
la interfaz supiera si el generador está encendido.

### Qué se hizo y por qué

- `routers/config.py`: `GET /api/v1/config/features`. `project_generator` solo es verdadero
  para un `admin` con `PROJECT_GENERATOR_ENABLED`.
- `platform/components/generator/GenerateProjectModal.jsx` (nuevo): describir la necesidad,
  responder lo que falte y las preguntas de riesgo.
- `platform/components/generator/DesignReview.jsx` (nuevo): agentes con sus instrucciones,
  flujo, controles con su motivo; editar, ordenar, quitar y aprobar.
- `platform/projectDesign.js` (nuevo): edición del diseño, funciones puras con tests de Node.
- `ProjectSelectionPage.jsx`: botón «Generar automáticamente».
- `DashboardPage.jsx` y selección de proyectos: etiqueta e icono para proyectos generados (se
  veía `generated` en crudo).
- Textos en `es.json` y `en.json`.

### Decisiones

- Los cambios de texto se revalidan al salir del campo; ordenar y quitar, al momento. Aprobar
  guarda antes lo que hay en pantalla.
- Un cambio inválido no se guarda: se muestran los motivos, se bloquea la aprobación y se
  puede volver a la propuesta inicial.
- No hay forma de volver a añadir un control o agente quitado, salvo volviendo a la propuesta
  inicial.

### Definition of Done

- [x] **AC12** — la pantalla de revisión.
- [x] **AC13** — hasta aprobar no existe el proyecto (comprobado en el navegador); la creación
  atómica es de #797.
- [x] **AC18** — sin `admin` no se ofrece la opción; la API ya respondía 403 (#798).

### Verificación

- `node --test frontend/src/platform/projectDesign.test.mjs` y
  `tests/test_frontend_project_design.py`.
- `npm run build` y `npm run build:public`.
- Navegador (Chromium, backend sobre una base temporal, **modelo simulado**): describir →
  preguntas → propuesta → quitar un agente (bloquea) → restaurar → editar y aprobar → proyecto
  creado con las instrucciones editadas. Sin errores de página.
- Suite completa del backend (Windows) → 3245 pasan, 39 omitidos, 2 fallan: los mismos que ya
  fallaban en `develop` (`test_frontend_gate.py` por CRLF y `test_no_tracked_databases.py` por
  `dev.db` abierta).

### Fuera de alcance / notas

- No se ha probado con un modelo real, en tema oscuro ni en inglés en el navegador.
- Cerrar el diálogo pierde la propuesta en la interfaz: no hay listado de diseños pendientes.
- Los motivos de validación llegan del backend en español (T29.12, #595).
- **Pendiente de decidir** (arrastrado de #797): editar después el perfil de un agente generado
  cambia `agent_profiles`, pero se ejecutan las instrucciones aprobadas.
