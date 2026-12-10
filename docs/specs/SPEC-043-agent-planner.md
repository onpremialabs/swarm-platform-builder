# SPEC-043: Planificador de agentes — el sistema propone qué agentes hacen falta y qué contexto requiere antes de redactar

- **Estado:** Ready
- **Autor:** Equipo de plataforma (borrador asistido)
- **Fecha:** 2026-11-26
- **Épica:** E31 (GitHub Project)
- **ADR relacionado:** ninguno (si el plan llega a poder **añadir** agentes que la plantilla no declara, hace falta un ADR)
- **Severidad:** 🟠 (la forma del pipeline la decide hoy el cliente y nada la valida contra lo que el artículo necesita)

> **Sin pantalla desde el 2026-12-10 (#816).** La pantalla «Plan de redacción» (T31.7) se
> quitó de la interfaz porque no aportaba a quien la usaba. La API del planificador sigue
> disponible; lo que esta spec dice de la pantalla ya no aplica.

> **Estado de autoría:** Ready (2026-11-29). Sin `[NEEDS CLARIFICATION]` abiertos (§9).
> Se apoya en [SPEC-036](SPEC-036-scientific-review-by-criteria.md) (AC9/T24.8: una
> pausa sin respuesta no es «continuar»), en [SPEC-042](SPEC-042-ollama-model-advisor.md)
> (perfil de modelo por agente) y en [SPEC-032](SPEC-032-publication-gate-framework.md)
> (aprobación humana final). No sustituye a ninguna.

> **Origen.** Prueba de punta a punta del 2026-11-26 con modelos pequeños de Ollama
> (`qwen2.5:7b-instruct`, `qwen3.5:9b`, `qwen3.5:4b`). Observaciones:
> 1. la secuencia de agentes (`flow_sequence`) la eligió **quien llama a la API**; sin
>    el Publicador en ella, el artículo se quedó **sin informe de compuerta** y sin
>    fuentes que comprobar;
> 2. el contexto y el RAG (qué papers, con qué DOI y autores) los preparó **a mano** la
>    persona: el Investigador se abstuvo tres veces por «fuentes verificadas
>    insuficientes» antes de que la biblioteca tuviera lo que exige la plantilla;
> 3. un Formateador de 4B **eliminó la sección Discusión** y el pipeline siguió; la
>    compuerta lo detectó después, no antes de gastar la ejecución;
> 4. el modelo de cada agente se eligió a mano, sin criterio por tarea.

## Clarifications

### Session 2026-11-27

- Q: Tras el reintento fallido del planificador, ¿qué ve la persona? → A: Error con el
  motivo por regla; no se ejecuta nada y la persona puede reintentar o editar el plan a
  mano (opción A). No hay secuencia por defecto en silencio ni «sugerida».
- Q: ¿Qué puede cambiar la persona del plan propuesto? → A: Quitar, reordenar y añadir
  agentes **del catálogo de la plantilla**, y cambiar el modelo recomendado de cada agente
  respetando SPEC-042 (opción C). Cada cambio revalida el plan entero y queda en la traza.
- Q: ¿Se permite una pausa humana a mitad de la ejecución? → A: No. La persona interviene
  solo antes (plan) y después (aprobación o revisor); un fallo detiene el pipeline con
  error y motivo y se reanuda con `resume` (opción A). Una pausa a mitad queda fuera de
  alcance y sería otra spec.
- Q: ¿Cómo se recoge el contexto antes del plan? → A: Un **agente conversacional previo**
  (opción B) conduce el diálogo con la persona y entrega un contexto estructurado al
  planificador. No hay formulario como vía principal. Como un modelo pequeño puede
  conducir mal un diálogo, el contexto que entrega se valida contra un esquema y, si no
  cumple, el plan no pasa a «listo para lanzar» (AC6, AC14).

### Session 2026-11-29

- Q: ¿Quién puede aprobar el plan? → A: La persona autora del artículo, o una persona
  administradora con el rol explícito. Quien aprueba queda registrado (quién y cuándo) y
  la regla de SPEC-032 se mantiene: quien lanzó el pipeline no aprueba la publicación de
  su propio artículo (AC15).

## 1. Problema

- **El plan lo pone el cliente, no el sistema.** `POST /agents/{article_id}/run` recibe
  `flow_sequence` en el cuerpo (`AgentRunRequest`) y solo lo valida con
  `validate_sequence` contra `flow_rules` (`routers/agents.py`, función de ejecución del
  pipeline). Nada comprueba que la secuencia sea **la que este artículo necesita**:
  cuántas fuentes verificadas hay, si el artículo ya tiene cuerpo, qué formato científico
  pide. Un cliente que olvida el Publicador pierde el informe de compuerta (`publicador.py`
  es quien llama a `evaluate_and_store`).
- **Las plantillas fijan cinco agentes.** `template.yaml` declara
  `investigador → redactor → revisor → formateador → publicador` y la interfaz los
  lanza todos. Un artículo que ya tiene investigación, o un texto ya redactado que solo
  hay que revisar y formatear, no necesita los cinco.
- **El contexto necesario no se pregunta.** La plataforma no pide a la persona el enfoque,
  las palabras clave ni comprueba que el RAG tenga lo que la plantilla exige
  (`research.min_sources`, `research.min_substantive_fragments`) **antes** de lanzar. El
  fallo aparece a mitad de ejecución, como abstención del Investigador.
- **Los modelos no se eligen por tarea.** La cascada `resolve_agent_model` aplica lo que
  haya, pero nada propone un modelo por agente según su tarea (SPEC-042 resuelve el
  encaje con el hardware; no el qué agente necesita qué capacidad).
- **La pausa a mitad de ejecución rompe el flujo ininterrumpido.** Hasta SPEC-036 AC9 la
  pausa de decisión humana (`await_decision`) devolvía «continuar» al vencer; con T24.8 el
  tiempo vencido ya no salta la revisión. Falta el diseño del otro lado: que la
  intervención humana ocurra **antes** (plan y contexto) y **después** (aprobación), no
  a mitad.

## 2. Objetivos / No-objetivos

- **Objetivos:**
  (a) un **planificador** que, dado el artículo y su contexto, propone con un LLM qué
  agentes de la plantilla se ejecutan, en qué orden y con qué modelo recomendado;
  (b) el plan se **valida siempre** contra `flow_rules` y contra el catálogo de agentes y
  capacidades de la plantilla: un plan inválido no se ejecuta;
  (c) antes de lanzar, un **agente conversacional de contexto** pregunta lo que falta y el
  sistema comprueba, de forma determinista, que el RAG cumple los mínimos de la plantilla;
  (d) tras aprobar el plan, la redacción corre **ininterrumpida** hasta el Publicador, sin
  pausa humana intermedia salvo error;
  (e) al terminar, el borrador queda en la **decisión humana final** existente: aprobar la
  publicación o designar a un revisor humano (SPEC-032);
  (f) el plan queda **trazado** (qué se propuso, qué se validó, qué cambió la persona).
- **No-objetivos:**
  - Que el LLM **invente agentes** o capacidades que la plantilla no declara: el
    planificador elige **entre** los de la plantilla, no los crea.
  - Sustituir el Flow Designer: el plan es un flujo concreto de un artículo; el diseñador
    sigue siendo la herramienta para editar plantillas.
  - Aplicar modelos o instalar nada en Ollama (SPEC-042 recomienda; esta spec solo
    **lee** su perfil de modelo).
  - Sustituir la aprobación humana final ni la compuerta de publicación (SPEC-032).
  - Decidir cuándo reescribir el borrador (regla de reversión, SPEC-036 T24.3).

## 3. Criterios de aceptación (Given/When/Then)

- [ ] **AC1** — *Given* un artículo con título, enfoque y palabras clave *When* se pide un
  plan *Then* el sistema devuelve una secuencia de agentes tomada **solo** de los que la
  plantilla del proyecto declara, con el motivo de cada uno, y la persiste ligada al
  artículo sin ejecutar nada.
- [ ] **AC2** — *Given* un plan propuesto por el LLM *When* se valida *Then* se comprueba
  con `validate_sequence` y `flow_rules` de la plantilla **y** que cada agente exista en el
  proyecto; un plan con un agente desconocido, un ciclo o un error de `flow_rules`
  **no se puede ejecutar**: la respuesta incluye el motivo por regla y nunca llega al
  motor.
- [ ] **AC3** — *Given* un plan inválido *When* el planificador lo propone *Then* se
  reintenta **una vez** con el motivo del fallo en el prompt; si el segundo plan también
  es inválido, la petición termina con error y motivo por regla, **sin** caer a una
  secuencia por defecto, ni en silencio ni como sugerencia; la persona puede reintentar
  o editar el plan a mano y se revalida entero.
- [ ] **AC4** — *Given* un artículo que ya tiene cuerpo *When* se planifica *Then* el plan
  puede omitir el Investigador y el Redactor (`satisfied_by_existing_output`), y un
  artículo sin cuerpo **siempre** incluye un redactor; en ambos casos el plan termina en
  el Publicador para que exista informe de compuerta.
- [ ] **AC5** — *Given* un proyecto con `research.min_sources` y
  `research.min_substantive_fragments` *When* el plan incluye al Investigador *Then* el
  sistema comprueba **sin LLM** cuántas fuentes verificadas y fragmentos sustantivos hay
  en la biblioteca del proyecto, y si no se alcanzan lo dice **antes** de lanzar, con lo
  que falta (por ejemplo «1 de 3 fuentes verificadas») y la acción que lo resuelve
  (subir un PDF, importar por DOI, completar autores).
- [ ] **AC6** — *Given* un contexto incompleto (sin enfoque, sin palabras clave, o RAG
  por debajo del mínimo) *When* se pide el plan *Then* el **agente conversacional de
  contexto** pregunta a la persona lo que falta, y el plan no pasa a «listo para lanzar»
  hasta que el contexto estructurado que entrega cumpla el esquema (enfoque, palabras
  clave, formato científico) o la persona descarte de forma explícita lo que falte.
- [ ] **AC14** — *Given* la conversación de contexto *When* el agente da por cerrado el
  contexto *Then* entrega un objeto estructurado validado contra un esquema, con las
  respuestas literales de la persona; un contexto que no valida (campos vacíos, JSON no
  válido, el modelo inventa respuestas que la persona no dio) **no pasa** al planificador y
  la conversación sigue o termina con error y motivo, sin rellenar huecos. La conversación
  tiene un tope de turnos y una caducidad, y ambos se declaran.
- [ ] **AC7** — *Given* un plan aprobado por una persona *When* se lanza *Then* el motor
  ejecuta **la secuencia del plan** y no la que mande el cliente; si el cliente envía otra
  `flow_sequence`, se ignora con aviso en el log y en la traza.
- [ ] **AC8** — *Given* un plan en ejecución *When* el Revisor no aprueba *Then* no hay
  pausa humana a mitad: el bucle vuelve al Redactor mientras queden vueltas y, agotadas,
  el artículo pasa a `requires_human_review` (SPEC-036 AC9). Una ejecución por plan **no
  abre ninguna pausa humana** (`await_decision`); un fallo la detiene con error y motivo y
  se reanuda con `resume`.
- [ ] **AC9** — *Given* una ejecución completada por el plan *When* termina *Then* el
  artículo queda `in_review` con su informe de compuerta, y la persona autora puede
  **aprobar la publicación o designar a un revisor humano**, con las reglas de SPEC-032
  (quien lanzó el pipeline no aprueba su propio artículo).
- [ ] **AC10** — *Given* un plan *When* se persiste *Then* la traza guarda: el contexto
  que recibió el planificador (sin datos personales), el modelo usado, el plan propuesto,
  el resultado de cada regla de validación, las preguntas hechas, **cada edición de la
  persona (diff, quién y cuándo)** y quién aprobó el plan y cuándo; y se lee por una ruta de explicabilidad como el resto de pasos (T9.1).
- [ ] **AC11** — *Given* un agente del plan con `model_profile` (SPEC-042) *When* se
  propone el plan *Then* cada agente lleva un **modelo recomendado** entre los instalados
  que cumplan su perfil, y el modelo de un agente **no coincide** con el del Redactor
  cuando el agente es el Revisor (SPEC-036 AC3); si no hay candidato adecuado, se dice en
  vez de elegir uno que no cumple.
- [ ] **AC12** — *Given* que el LLM del planificador no responde o devuelve JSON no
  válido *When* se pide un plan *Then* falla **cerrado** con el motivo (como el Revisor,
  SPEC-036 AC2): no se devuelve un plan inventado.
- [ ] **AC13** — *Given* el evaluador EDD *When* se añaden casos del planificador *Then*
  hay un dataset golden (plan válido y mínimo para un caso dado) y uno de regresiones
  (plan que omite el Publicador, que incluye un agente inexistente, que omite el
  redactor sin cuerpo previo), con su `provenance` declarada.

- [ ] **AC15** — *Given* un plan en estado `proposed` *When* alguien intenta aprobarlo
  *Then* solo se acepta de la persona autora del artículo o de una persona administradora
  con el rol explícito; cualquier otra recibe 403, y la aprobación guarda quién y cuándo
  (AC10). Aprobar el plan no equivale a aprobar la publicación (AC9, SPEC-032).

## 4. Diseño propuesto

- **Planificador como capacidad y como paso previo.** Un módulo `platform/planner/` con
  tres piezas: (1) `catalog.py` construye, desde `template.yaml` y los perfiles de BD, el
  catálogo del que el LLM puede elegir (agentes, capacidades, `model_profile`);
  (2) `propose.py` llama al LLM con `call_llm`, temperatura baja y esquema JSON;
  (3) `validate.py` aplica `validate_sequence` + `flow_rules` + existencia en el catálogo.
  El planificador **no es un nodo del grafo**: corre antes del grafo, por eso no necesita
  un agente más en la plantilla.
- **Contrato de API** (`routers/agents.py` o un router nuevo `routers/plans.py`):
  - `POST /agents/{article_id}/plan` con `{context_hint?, answers?}` → `{plan_id, agents[],
    models, rag_check, questions[], rationale, valid, issues[]}`. No ejecuta.
  - `PUT /agents/{article_id}/plan/{plan_id}` para que la persona edite el plan: quitar,
    reordenar o añadir agentes **del catálogo de la plantilla** y cambiar el modelo de
    cada agente (solo entre los que cumplen su `model_profile`, SPEC-042). Cada edición se
    revalida entero con las mismas reglas que la propuesta del LLM, y el plan anterior
    pasa a `superseded` con el diff (quién, cuándo, qué cambió).
  - `POST /agents/{article_id}/plan/{plan_id}/approve` fija quién y cuándo.
  - `POST /agents/{article_id}/run` acepta `plan_id`; con `plan_id`, `flow_sequence` se
    toma del plan (AC7). Sin `plan_id` se mantiene el comportamiento de hoy
    (compatibilidad) hasta que el frontend migre.
- **Agente conversacional de contexto** (AC6, AC14): corre **antes** del planificador y
  tampoco es un nodo del grafo. Conduce un diálogo por turnos (`POST
  /agents/{article_id}/context/turns` con el mensaje de la persona → respuesta del agente
  y estado `open|ready|failed`), con un tope de turnos y una caducidad declarados en la
  plantilla (`planner.context_max_turns`, `planner.context_ttl_minutes`). Lo que el agente
  recoge se **extrae a un objeto estructurado** (enfoque, palabras clave, formato
  científico, respuestas a las preguntas del planificador) que se valida con esquema;
  nunca se pasa el texto libre del diálogo al planificador. Se persiste en
  `context_conversations` (turnos con rol, texto, modelo, fecha) y entra en
  `data-retention.md`. Los mensajes de la persona no se envían a servicios externos fuera
  de los proveedores de LLM configurados.
- **Comprobación de RAG sin LLM** (AC5): reutiliza lo que ya calcula el Investigador
  (`research.min_sources`, `min_substantive_fragments`, fuentes verificadas de la
  biblioteca del proyecto, namespace de `project_context.py`). Un solo sitio compone esa
  cuenta para que el aviso previo y la abstención no se contradigan.
- **Datos:** tabla `agent_plans` (id, article_id, project_id, plan JSON, context digest,
  model, validation JSON, status `proposed|approved|superseded`, approved_by,
  approved_at). Migración Alembic, nunca SQL a mano; actualizar
  `docs/governance/data-retention.md` (hay un test que lo comprueba).
- **Traza:** el plan se enlaza a `agent_runs` y su propuesta queda como paso de
  explicabilidad (`agent_run_steps`) para que lo lea el panel «Por qué este resultado».
- **Frontend:** `platform/` (no importa de `projects/`). Pantalla «Plan de redacción»
  con el chat de contexto, el plan propuesto y editable, el estado del RAG y el botón de
  aprobar; las
  cadenas van por i18n (es/en) y los dos builds Vite deben pasar.
- **Modelos:** el planificador recomienda; la cascada `resolve_agent_model` sigue
  decidiendo. La asignación por tarea que sirvió en la prueba del 2026-11-26 (verificación
  JSON y descomposición → `qwen2.5:7b-instruct`; prosa → `qwen3.5:9b`; revisor distinto del
  redactor) es el **caso de prueba** de AC11, no una tabla fija en el código.

## 5. Riesgos y mitigaciones

| Riesgo | Impacto | Mitigación |
|--------|---------|------------|
| Un modelo pequeño conduce mal el diálogo (se desvía, inventa respuestas, no cierra) | Contexto falso o conversación sin fin | Extracción estructurada validada con esquema y respuestas literales (AC14); tope de turnos y caducidad; falla cerrado sin rellenar huecos. |
| La conversación guarda texto de la persona | Datos en reposo sin política | Tabla en `data-retention.md` con ventana `RETENTION_*` y test que lo comprueba. |
| El LLM propone un plan válido pero malo (omite el Revisor «porque sí») | Se publica sin revisión automática | `flow_rules` ya avisa de publicar sin revisor; añadir regla de plantilla `requires` para proyectos de paper. El plan lo aprueba una persona. |
| Un modelo pequeño no sabe planificar | Planes inválidos o vacíos | Falla cerrado (AC12) y reintento acotado (AC3); el esquema JSON es corto y el catálogo es cerrado. |
| El plan «inventa» agentes o capacidades | Ejecución fuera de la plantilla | Catálogo cerrado + validación de existencia (AC2); test estructural. |
| Dos fuentes de verdad de la secuencia (`flow_sequence` y plan) | Comportamiento incoherente | Con `plan_id` manda el plan (AC7); sin él, el camino actual hasta la migración del frontend. |
| El aviso previo del RAG y la abstención del Investigador divergen | La persona ve «listo» y luego se abstiene | Un único cálculo compartido (§4). |
| Coste/latencia de una llamada más antes de cada ejecución | Más espera | Una llamada corta con catálogo pequeño; plan reutilizable mientras el contexto no cambie. |

## 6. Plan de pruebas

- Conversación de contexto (AC6, AC14): con LLM simulado, el contexto que no valida no
  llega al planificador; una respuesta inventada por el modelo que la persona no dio se
  rechaza; el tope de turnos y la caducidad cortan la conversación con motivo.
- Unitarias: catálogo cerrado; validación contra `flow_rules` (plan sin publicador, con
  agente inexistente, con ciclo); reintento único y fallo cerrado con LLM simulado.
- Integración: `POST /plan` → `approve` → `run` con `plan_id` ejecuta la secuencia del
  plan y no la del cuerpo (AC7); artículo con cuerpo omite investigador y redactor (AC4);
  RAG por debajo del mínimo devuelve el aviso con lo que falta (AC5).
- Estructurales: el planificador no importa agentes concretos; `platform/` no importa de
  `projects/` (`test_frontend_layers.py`).
- EDD: golden y regresiones del planificador con `provenance` (AC13).
- Manual con Ollama real: repetir la prueba punta a punta del 2026-11-26 **sin** preparar
  la secuencia a mano; el informe distingue lo que decidió el planificador de lo que hizo
  la persona.

## 7. Impacto operativo / observabilidad

- Tabla nueva `agent_plans` por migración Alembic; `data-retention.md` actualizado.
- Métricas: planes propuestos / válidos / rechazados por regla, reintentos, tiempo del
  planificador, planes editados por la persona.
- Compatibilidad: `flow_sequence` sigue funcionando sin `plan_id`; el *rollback* es
  desactivar el uso de `plan_id` en el frontend.

## 8. Backlog (sincronización SDD)

```yaml
# sdd-sync v1
epic:
  id: E31
  title: Planificador de agentes y contexto previo a la redacción
  area: area/backend
tasks:
  - id: T31.1
    title: "Catálogo cerrado de agentes y validación del plan contra flow_rules y el proyecto"
    sev: high
    depends_on: []
    acceptance: [AC2, AC4]
  - id: T31.2
    title: "Planificador LLM: propuesta con esquema JSON, reintento único con el motivo y fallo cerrado"
    sev: high
    depends_on: [T31.1]
    acceptance: [AC1, AC3, AC12]
  - id: T31.3
    title: "Comprobación determinista del RAG contra los mínimos de la plantilla antes de lanzar"
    sev: high
    depends_on: [T31.1]
    acceptance: [AC5]
  - id: T31.9
    title: "Agente conversacional de contexto: diálogo por turnos, extracción estructurada validada, tope de turnos y caducidad"
    sev: high
    depends_on: [T31.1]
    acceptance: [AC6, AC14]
  - id: T31.4
    title: "Persistencia del plan (agent_plans), aprobación y traza de explicabilidad"
    sev: medium
    depends_on: [T31.2]
    acceptance: [AC10]
  - id: T31.5
    title: "Ejecutar por plan_id: la secuencia del plan manda y la ejecución es ininterrumpida hasta el Publicador"
    sev: high
    depends_on: [T31.4]
    acceptance: [AC7, AC8, AC9, AC15]
  - id: T31.6
    title: "Modelo recomendado por agente según su perfil, con Revisor distinto del Redactor"
    sev: medium
    depends_on: [T31.2]
    acceptance: [AC11]
  - id: T31.7
    title: "Pantalla «Plan de redacción»: chat de contexto, plan, estado del RAG, edición y aprobación (es/en)"
    sev: medium
    depends_on: [T31.5, T31.9]
    acceptance: [AC1, AC6, AC9]
  - id: T31.8
    title: "Datasets EDD del planificador (golden y regresiones) con provenance declarada"
    sev: medium
    depends_on: [T31.2]
    acceptance: [AC13]
```

## 9. Preguntas abiertas

Ninguna abierta. Q5 (quién aprueba el plan) se cerró el 2026-11-29 → AC15.
