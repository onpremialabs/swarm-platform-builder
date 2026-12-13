# SPEC-046: Tipos de paper — propuesta de diseño y descripción de sistema

- **Estado:** Draft
- **Autor:** Equipo de la plataforma
- **Fecha:** 2026-12-13
- **Épica:** E34 (GitHub Project)
- **ADR relacionado:** ADR-0011 (compuerta con falla cerrada), ADR-0013 (fuentes del autor)
- **Issues de origen:** #845; depende de #841. Relacionadas: #842, SPEC-033, SPEC-034

## 1. Problema

El proyecto «Paper científico» produce un solo tipo de documento: IMRaD.

- `backend/projects/paper-cientifico/template.yaml` fija
  `gate.structure.sections: [introduction, methods, results, discussion, references]`.
- `backend/projects/paper-cientifico/agents/redactor.agent.md` pide esas mismas secciones.
- `backend/app/platform/capabilities/subqueries.py` busca evidencia solo para problema, método,
  resultados y limitaciones.

Un paper de propuesta («lo que se va a construir») no tiene resultados, y uno que describe un
sistema mezcla lo que existe con lo que está previsto. En las ejecuciones del 2026-12-13 sobre
OPAAS (versión 0.4.0 implementada más una arquitectura propuesta):

- la sección «Resultados» se llenó con hallazgos de otro paper presentados como propios;
- un texto afirmó que un sandbox no implementado estaba disponible, pese a que la descripción
  pedía separarlo, y el Revisor lo puntuó 85/100 (#842);
- el texto final hubo que escribirlo a mano.

## 2. Objetivos / No-objetivos

- **Objetivos:**
  - Elegir el tipo de paper al ejecutar, declarado como dato de la plantilla.
  - Dar soporte a `design_proposal` y `system_description`, y conservar `empirical` (IMRaD)
    como tipo por defecto.
  - Que secciones, sub-preguntas de búsqueda, instrucciones del Redactor, rúbrica del Revisor y
    compuerta salgan del tipo elegido.
  - Que el estado «implementado / planificado» lo declare la persona y no lo redacte el modelo.
- **No-objetivos:**
  - Revisión de literatura, posición, protocolo y caso de estudio (specs posteriores).
  - Búsqueda en la web general o scraping: el descubrimiento sigue siendo el de SPEC-034.
  - La entrada «propuesta del autor» en sí (#841): aquí solo se consume.
  - Generar figuras o diagramas.
  - Cambiar el proyecto AlejandrIA Magazine.
  - Verificar con un LLM que cada frase respeta el estado declarado (#842).

## 3. Criterios de aceptación (Given/When/Then)

- [ ] **AC1** — *Given* una plantilla con un bloque `paper_types` *When* se carga *Then* cada tipo
  declara identificador, nombre, secciones con sus títulos en `es` y `en`, sub-preguntas,
  instrucciones del Redactor y criterios del Revisor; un campo que falta, una sección repetida o
  un tipo por defecto inexistente es un error al cargar.
- [ ] **AC2** — *Given* el modal de ejecución de un proyecto con varios tipos *When* la persona
  lanza el pipeline *Then* el tipo elegido queda guardado en el artículo y en la traza de la
  ejecución, y una reejecución o reanudación usa ese mismo tipo.
- [ ] **AC3** — *Given* una ejecución sin tipo (artículos previos, clientes de la API, proyectos
  sin `paper_types`) *When* corre el pipeline *Then* la estructura, las sub-preguntas y la
  compuerta son las actuales.
- [ ] **AC4** — *Given* el tipo `design_proposal` *When* se redacta *Then* el borrador sigue, en
  este orden: resumen, problema, trabajo relacionado y brecha, diseño propuesto, plan de
  validación, riesgos y limitaciones, referencias; y no tiene sección de resultados.
- [ ] **AC5** — *Given* el tipo `system_description` *When* se redacta *Then* el borrador sigue, en
  este orden: resumen, motivación, trabajo relacionado, arquitectura, estado de implementación,
  evaluación ilustrativa, limitaciones, disponibilidad, referencias. «Evaluación ilustrativa» es
  opcional y solo aparece si la propuesta del autor aporta mediciones.
- [ ] **AC6** — *Given* un artículo de cualquier tipo *When* la compuerta lo evalúa (en el
  Publicador o al reevaluar) *Then* exige las secciones de **ese** tipo y el informe nombra el
  tipo; una sección ausente o fuera de orden bloquea.
- [ ] **AC7** — *Given* una lista de componentes con estado `implemented` o `planned` declarada
  por la persona *When* se compone el manuscrito *Then* la tabla de estado se genera de forma
  determinista desde esa lista, sin pasar por el LLM, y el Redactor y el Revisor la reciben.
- [ ] **AC8** — *Given* el tipo `system_description` sin lista de componentes *When* la persona
  intenta ejecutar *Then* se le pide antes de lanzar y no corre ningún agente.
- [ ] **AC9** — *Given* un tipo sin sección de resultados *When* el Investigador genera
  sub-preguntas *Then* usa las del tipo y ninguna es de resultados.
- [ ] **AC10** — *Given* una sección que necesita fuentes externas y queda sin evidencia
  sustantiva *When* termina la investigación *Then* se informa qué sección es y se ofrece buscar
  candidatos verificados (SPEC-034) con sus sub-preguntas; ningún candidato se cita sin que la
  persona lo acepte.
- [ ] **AC11** — *Given* los datasets EDD de cada tipo nuevo *When* corre el gate *Then* hay un
  `golden` que pasa y un `regressions` que falla con una sección de resultados en una propuesta y
  con un componente `planned` descrito como disponible.
- [ ] **AC12** — *Given* un tipo que declara `min_sources` *When* corre el Investigador *Then* la
  abstención usa ese mínimo; sin declararlo usa el del proyecto, y ni la petición ni el artículo
  pueden cambiarlo.
- [ ] **AC13** — *Given* un artículo ya redactado *When* se edita sin ejecutar el pipeline *Then*
  su tipo no se puede cambiar; *When* se reejecuta con otro tipo *Then* la aprobación previa queda
  anulada.
- [ ] **AC14** — *Given* una propuesta del autor (#841) *When* la persona elige un tipo que usa
  componentes *Then* se le propone la lista extraída de ella y nada de la lista se usa hasta que la
  confirma o la corrige.

## 4. Diseño propuesto

- **Plantilla.** Bloque `paper_types` en `template.yaml` (esquema v1, opcional), cargado y validado
  en `backend/app/platform/projects/`. `gate.structure` actual equivale al tipo `empirical`.
- **Datos.** Columna `articles.paper_type` (nula = tipo por defecto) y lista de componentes con
  estado, por migración Alembic.
- **API.** `AgentRunRequest` admite `paper_type` y `components`. Un tipo no declarado → 422.
- **Motor.** El tipo viaja en `AgentState`. Lo leen `subqueries.py`, `redactor.py`, `revisor.py`,
  `draft_integrity.required_sections` y la compuerta. El motor no nombra ningún tipo concreto.
- **Criterio de compuerta.** `imrad_structure` conserva su identificador para no invalidar informes
  guardados; la etiqueta que ve la persona pasa a ser «Estructura del tipo».
- **`article_outline`.** Si la persona escribe una estructura propia, hoy no se exigen secciones
  (`redactor.py`). Con tipo elegido, las secciones del tipo mandan y el esquema libre solo añade
  subsecciones.
- **Frontend.** Selector de tipo y editor de la lista de componentes en el modal de ejecución, con
  textos en los catálogos es/en.

### Decisiones

- **Mínimo de fuentes.** Cada tipo declara su `min_sources`; si no lo declara, vale el del
  proyecto (3 por defecto). Sigue siendo de la plantilla: el autor no lo baja desde el artículo.
- **Lista de componentes.** Se propone desde la propuesta del autor (#841) y la persona la
  confirma. Mientras #841 no exista, la escribe a mano.
- **Cambio de tipo.** El tipo de un artículo ya redactado solo cambia reejecutando el pipeline,
  y eso anula la aprobación.

## 5. Riesgos y mitigaciones

| Riesgo | Impacto | Mitigación |
|--------|---------|------------|
| Un modelo local sigue describiendo lo planificado como hecho | El paper miente sobre el producto | Tabla determinista (AC7), dataset de regresión (AC11) y #842; la aprobación humana sigue siendo obligatoria |
| Un tipo se usa para eludir la exigencia de resultados | Publicación de un estudio sin datos | El tipo figura en el informe de la compuerta y en el manuscrito (AC6) |
| Los artículos previos cambian de veredicto al reevaluarse | Aprobaciones invalidadas | Tipo por defecto idéntico al actual (AC3) |
| Componentes y propuesta como entrada no confiable | Inyección de instrucciones | Se tratan como dato delimitado, con límites de tamaño; la tabla se escapa al exportar |

Seguridad y datos: no abre egress nuevo; el descubrimiento sigue por `safe_get` (SPEC-024). La
lista de componentes es contenido del autor y sigue la retención del artículo.

## 6. Plan de pruebas

| AC | Validación |
|----|------------|
| AC1 | Unitarios de carga de plantilla, válidas e inválidas |
| AC2, AC3, AC8 | Integración de la API de ejecución y de reanudación; test de migración |
| AC4, AC5, AC6 | Unitarios de la compuerta y de `required_sections` por tipo |
| AC7 | Unitario de la composición: la tabla coincide con la lista y no hay llamada al LLM |
| AC9, AC10 | Unitarios de sub-preguntas y cobertura, con LLM y RAG simulados |
| AC11 | `python -m evals.agent_behavior.gate` |
| AC12 | Unitarios de la abstención con y sin mínimo por tipo |
| AC13 | Integración: edición sin cambio de tipo y reejecución que anula la aprobación |
| AC14 | Unitario de la propuesta de lista (LLM simulado) e integración de la confirmación |

Manual: generar la propuesta de OPAAS con cada tipo nuevo y comparar con el paper original.

## 7. Impacto operativo / observabilidad

- Una migración; reversible con `alembic downgrade -1`.
- La traza de la ejecución registra el tipo.
- Sin `paper_types` en la plantilla no cambia nada, así que se puede desplegar por proyecto.
- Toca prompts de agentes: aplica la DoR de evaluación (`docs/governance/edd-discipline.md`).

## 8. Backlog (sincronización SDD)

```yaml
# sdd-sync v1
epic:
  id: E34
  title: Tipos de paper — propuesta de diseño y descripción de sistema
  area: area/backend
tasks:
  - id: T34.1
    title: Bloque paper_types en la plantilla, con validación al cargar
    sev: high
    depends_on: []
    acceptance: [AC1, AC3, AC12]
  - id: T34.2
    title: Migración, API y estado del pipeline para el tipo y los componentes
    sev: high
    depends_on: [T34.1]
    acceptance: [AC2, AC3, AC8, AC13]
  - id: T34.3
    title: Secciones, sub-preguntas y compuerta según el tipo
    sev: high
    depends_on: [T34.2]
    acceptance: [AC4, AC5, AC6, AC9, AC10, AC12]
  - id: T34.4
    title: Tabla determinista de estado de implementación
    sev: high
    depends_on: [T34.2]
    acceptance: [AC7]
  - id: T34.5
    title: Selector de tipo y editor de componentes en la interfaz
    sev: medium
    depends_on: [T34.2]
    acceptance: [AC2, AC8]
  - id: T34.7
    title: Proponer la lista de componentes desde la propuesta del autor y confirmarla
    sev: medium
    depends_on: [T34.4, T34.5, "#841"]
    acceptance: [AC14]
  - id: T34.6
    title: Perfiles, prompts y datasets EDD de los dos tipos nuevos
    sev: high
    depends_on: [T34.3, T34.4, "#841"]
    acceptance: [AC4, AC5, AC11]
```
