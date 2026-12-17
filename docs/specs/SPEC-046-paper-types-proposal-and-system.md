# SPEC-046: Tipos de paper — propuesta de diseño y descripción de sistema

- **Estado:** Ready
- **Autor:** Equipo de la plataforma
- **Fecha:** 2026-12-13
- **Épica:** E34 (GitHub Project)
- **ADR relacionado:** ADR-0011 (compuerta con falla cerrada), ADR-0013 (fuentes del autor)
- **Issues de origen:** #845; incorpora #841 (T34.10). Relacionadas: #842, #521, SPEC-033, SPEC-034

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
  - Subir la propuesta del autor y marcarla como tal, sin que se cite (#841).
- **No-objetivos:**
  - Revisión de literatura, posición, protocolo y caso de estudio (specs posteriores).
  - Búsqueda en la web general o scraping: el descubrimiento sigue siendo el de SPEC-034.
  - Medir el parecido de estilo de la prosa: «parecido a un paper de su tipo» significa sus
    secciones, en orden, y todas las tablas confirmadas del autor (AC6, AC15).
  - Generar figuras o diagramas.
  - Cambiar el proyecto Publicaciones.
  - Verificar con un LLM que cada frase respeta el estado declarado (#842).

## Clarifications

### Session 2026-12-13

- Q: Cuando hay una propuesta del autor, ¿qué debe conservar el paper generado? → A: El modelo redacta el texto; las tablas del autor y sus cifras se copian tal cual en la sección que corresponde.
- Q: ¿En qué formato se sube una propuesta cuyas tablas hay que copiar? → A: LaTeX, Markdown o PDF; las tablas extraídas de un PDF las revisa y corrige la persona antes de ejecutar.
- Q: ¿Qué hace la compuerta ante una sección de resultados en una propuesta? → A: La bloquea.
- Q: ¿Dónde van las mediciones previas que aporta una propuesta? → A: En una sección opcional «Evidencia preliminar», que solo existe si el autor aporta mediciones.
- Q: ¿Qué hacer con una cifra del texto que no está en la propuesta ni en el fragmento citado junto a ella? → A: La compuerta bloquea.
- Q: ¿Cuentan como origen de una cifra la descripción escrita al ejecutar y la lista de componentes confirmada? → A: Sí.
- Q: ¿Dónde se define la subida de la propuesta del autor? → A: En esta spec, como tarea propia, enlazada con #841.

## 3. Criterios de aceptación (Given/When/Then)

- [ ] **AC1** — *Given* una plantilla con un bloque `paper_types` *When* se carga *Then* cada tipo
  declara identificador, nombre, secciones con sus títulos en `es` y `en`, secciones prohibidas, sub-preguntas,
  instrucciones del Redactor, criterios del Revisor, el origen del contenido de cada sección
  (AC20) y qué secciones son opcionales y dónde van; `min_sources` es opcional. El tipo por
  defecto solo declara identificador y nombre: sus secciones son las de `gate.structure` y lo
  demás es lo actual. Un campo que falta, una sección repetida, un tipo por defecto inexistente
  o un tipo por defecto que declare secciones es un error al cargar.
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
  limitaciones, disponibilidad, referencias; y no tiene sección de resultados.
- [ ] **AC6** — *Given* un artículo de cualquier tipo *When* la compuerta lo evalúa (en el
  Publicador o al reevaluar) *Then* exige las secciones de **ese** tipo y el informe nombra el
  tipo; una sección ausente o fuera de orden bloquea, y también una
  sección que el tipo declara prohibida (en `design_proposal`, resultados con cualquiera de sus
  títulos en `es` y `en`; también en `system_description`). Una sección opcional ausente no
  bloquea; presente fuera de su sitio, sí. En los dos tipos nuevos el manuscrito declara su tipo
  en la cabecera. «Bloquear» significa un criterio `blocking`: con `gate_enforce: false` se puede
  aprobar, pero no exportar la versión final.
- [ ] **AC7** — *Given* una lista de componentes con estado `implemented` o `planned` declarada
  por la persona *When* se compone el manuscrito *Then* la tabla de estado se genera de forma
  determinista desde esa lista, sin pasar por el LLM, y el Redactor y el Revisor la reciben. En
  `design_proposal` la lista es opcional y lo listado es `planned` salvo que la persona marque
  otra cosa; sin lista no hay tabla.
- [ ] **AC8** — *Given* el tipo `system_description` sin lista de componentes *When* la persona
  intenta ejecutar *Then* se le pide antes de lanzar y no corre ningún agente.
- [ ] **AC9** — *Given* un tipo sin sección de resultados *When* el Investigador genera
  sub-preguntas *Then* usa las del tipo y ninguna es de resultados.
- [ ] **AC10** — *Given* una sección que necesita fuentes externas y queda sin evidencia
  sustantiva *When* termina la investigación *Then* se informa qué sección es y se ofrece buscar
  candidatos verificados (SPEC-034) con sus sub-preguntas; ningún candidato se cita sin que la
  persona lo acepte. El pipeline no se pausa: la sección se escribe diciendo que las fuentes no
  aportan evidencia, cuenta como presente en la compuerta y queda listada en el informe; aceptar
  candidatos exige reejecutar. La abstención por `min_sources` sigue deteniendo la ejecución.
- [ ] **AC11** — *Given* los datasets EDD de cada tipo nuevo *When* corre el gate *Then* hay un
  `golden` que pasa y un `regressions` que falla con una sección de resultados en una propuesta y
  con un componente `planned` descrito como disponible.
- [ ] **AC12** — *Given* un tipo que declara `min_sources` *When* corre el Investigador *Then* la
  abstención usa ese mínimo; sin declararlo usa el del proyecto, y ni la petición ni el artículo
  pueden cambiarlo.
- [ ] **AC13** — *Given* un artículo ya redactado *When* se edita sin ejecutar el pipeline *Then*
  su tipo no se puede cambiar; *When* se reejecuta con otro tipo *Then* la aprobación previa queda
  anulada, y un flujo sin Redactor con un tipo distinto del guardado se rechaza con 409.
- [ ] **AC14** — *Given* una propuesta del autor (#841) *When* la persona elige un tipo que usa
  componentes *Then* se le propone la lista extraída de ella y nada de la lista se usa hasta que la
  confirma o la corrige.
- [ ] **AC15** — *Given* una propuesta del autor con tablas *When* se compone el manuscrito *Then*
  cada tabla aparece en la sección que le corresponde con las mismas filas, columnas y celdas,
  insertada sin pasar por el LLM; una tabla que no se puede leer o ubicar se avisa a la persona y
  no se sustituye por una versión redactada.
- [ ] **AC16** — *Given* una propuesta en PDF, LaTeX o Markdown *When* se extraen sus tablas *Then*
  la persona ve cada una antes de ejecutar y puede corregirla o descartarla, elegir la sección del
  tipo donde va y marcarla como «mediciones»; la revisión se guarda con el artículo y se puede
  retomar; una tabla extraída de un PDF no se usa hasta que la confirma.
- [ ] **AC17** — *Given* un manuscrito `design_proposal` o `system_description` *When* la
  compuerta lo evalúa *Then* bloquea cada cifra del cuerpo que no aparece en ninguno de estos
  orígenes: la propuesta del autor, el título y la descripción que la persona escribió al
  ejecutar, la lista de componentes y las tablas confirmadas, o el fragmento de la cita que la
  acompaña; y la lista con su frase. No se examinan la sección de referencias, los DOI, las URL ni
  las líneas de metadatos (autores, afiliación, fecha). Las versiones
  («0.4.0»), los nombres con número («SHA-256»), los años de las citas y la numeración de
  secciones y listas, y los enteros del 0 al 12 sin unidad ni «%» («3 modos», «4 fases») no
  cuentan como cifras. Dos cifras son la misma tras unificar el separador decimal y quitar el de
  miles; no se admite redondeo y «%» forma parte de la cifra. La comprobación no usa el LLM.
- [ ] **AC18** — *Given* una tabla del autor que la persona marcó como «mediciones» *When* se
  compone el manuscrito *Then* aparece en «evidencia preliminar» (`design_proposal`, entre trabajo
  relacionado y diseño propuesto) o en «evaluación ilustrativa» (`system_description`, entre estado
  de implementación y limitaciones); sin ninguna tabla así marcada, la sección no existe.
- [ ] **AC19** — *Given* el Revisor con un tipo nuevo *When* evalúa *Then* aplica: en
  `design_proposal`, problema, brecha respecto al trabajo relacionado, coherencia del diseño y
  plan de validación; en `system_description`, motivación, brecha respecto al trabajo relacionado,
  coherencia de la arquitectura y que lo descrito coincida con la tabla de estado. Ninguno puntúa
  resultados.
- [ ] **AC20** — *Given* un tipo nuevo *When* se redacta *Then* cada sección se escribe desde su
  origen declarado: `literature` (problema o motivación, y trabajo relacionado) usa fuentes
  externas; `author` (las demás) usa la propuesta, la descripción y la lista confirmada, no exige
  literatura ni se marca «sin cobertura», y no añade hechos que ese material no contenga; el
  resumen solo resume las otras secciones. «Disponibilidad» sin datos del autor dice «no
  declarada». Sin propuesta y sin descripción, se pide una antes de lanzar y no corre ningún
  agente.
- [ ] **AC21** — *Given* un archivo LaTeX, Markdown o PDF *When* la persona lo sube y lo marca como
  «propuesta del autor», en cualquier tipo, *Then* guía contenido y estructura, no se cita, no
  figura en la bibliografía y no cuenta para `min_sources`; otro formato o un archivo ilegible se
  rechaza con un mensaje. Un artículo tiene como máximo una propuesta: subir otra la sustituye y
  anula las tablas y la lista confirmadas.
- [ ] **AC22** — *Given* un tipo no declarado, más de 50 componentes o un nombre de más de 200
  caracteres *When* se pide la ejecución *Then* se rechaza con 422 y no corre ningún agente; con
  más de 20 tablas o 2 000 celdas se avisa y no se puede ejecutar hasta descartar las que sobran.

## 4. Diseño propuesto

- **Plantilla.** Bloque `paper_types` en `template.yaml` (esquema v1, opcional), cargado y validado
  en `backend/app/platform/projects/`. `gate.structure` es la única declaración de las secciones
  del tipo `empirical`. Forma (T34.1, `platform/projects/paper_types.py`): `default` y `types`;
  `origin` es `literature`, `author`, `summary` o `bibliography`; cada sección `literature` tiene
  al menos una sub-pregunta con `{titulo}`; las secciones opcionales se marcan con `optional` y
  ocupan su lugar en la lista. El bloque exige `gate.structure` con títulos.
  `requires_components: true` (T34.2; opcional, no en el tipo por defecto) marca los tipos que no
  se ejecutan sin lista de componentes.
- **Datos.** Columna `articles.paper_type` (nula = tipo por defecto), descripción de la ejecución
  y lista de componentes con estado, por migración Alembic. La descripción se guarda para que
  reevaluar la compuerta dé el mismo resultado.
- **Ejecución** (T34.2, `platform/paper_run.py`). Sin `paper_type` se usa el del artículo; sin
  `components`, la lista guardada (`[]` la vacía). Elegir el tipo por defecto guarda `NULL`. Una
  reanudación usa lo guardado y rechaza con 409 un tipo distinto. La descripción guardada solo se
  recupera con un tipo distinto del por defecto. Al cambiar de tipo, además de anular la
  aprobación, el artículo en `published`, `approved` o `in_review` vuelve a `draft`, y el informe
  de compuerta de otro tipo deja de estar vigente. Redactor = `writer_agents` del catálogo.
- **API.** `AgentRunRequest` admite `paper_type` y `components` (máximo 50, con nombres de hasta
  200 caracteres). Un tipo no declarado → 422. Al lanzar un plan del planificador (SPEC-043) el
  tipo se elige igual, en el lanzamiento.
- **Motor.** El tipo viaja en `AgentState`. Lo leen `subqueries.py`, `redactor.py`, `revisor.py`,
  `draft_integrity.required_sections` y la compuerta. El motor no nombra ningún tipo concreto.
- **Secciones prohibidas.** Cada tipo puede declararlas; la compuerta las busca por título, sin LLM.
- **Reglas por tipo** (T34.3, `platform/paper_type_rules.py`). El tipo por defecto no pasa por
  ellas. Las sub-preguntas son las declaradas, sin que el modelo proponga otras; solo se le pide
  su traducción. Las opcionales se reconocen en cualquier idioma. Una sección prohibida se busca en
  encabezados `#` y en líneas enteras en negrita, en todos los idiomas. La declaración
  «**Tipo de paper:** <nombre>» la ponen el Formateador y el Publicador en la cabecera, y la
  compuerta bloquea si falta. Un tipo guardado que la plantilla ya no declara deja la estructura
  `not_verified`. Un tipo distinto del por defecto sin descripción → 422 `description_required`
  (hasta T34.10, la descripción es el único material del autor). Las secciones sin evidencia van
  en el informe (`uncovered_sections`, se conservan al reevaluar), en la traza
  (`research_coverage.search_offer`) y en el evento SSE `coverage_gap`.
- **Cifras sin origen.** Criterio determinista, activado por tipo. Es la misma regla que SPEC-033
  (T21.6, #521) prevé para IMRaD, con otro origen (identificador del log, solo en Resultados). Se
  comparte el extractor y normalizador de cifras, no la regla: lo escribe la primera tarea que
  llegue y la otra lo reutiliza, sin dependencia que bloquee.
  Implementado en T34.9 (`platform/figures.py` el extractor, `publication_gate/unsourced_figures.py`
  el criterio). Decisiones que AC17 no fijaba:
  - **Identificador y activación.** El criterio es `unsourced_figures`; lo activa el tipo con
    `unsourced_figures: true` en `template.yaml` (los dos tipos nuevos), así que la compuerta no
    nombra tipos y un tipo que no lo declara, o ninguno, queda igual (AC3). Responsable: el Redactor.
  - **Origen «fragmento de la cita que la acompaña».** Vale el `excerpt` de una cita del mapa cuya
    frase (`claim`) es la de la cifra; el fragmento de otra cita no sirve.
  - **Tablas confirmadas.** Aún no existen (T34.8): entran por `register_origin_provider`, que
    aporta textos de origen sin tocar la compuerta.
  - **Informe vigente.** El informe guarda la huella de los orígenes (`figure_origins_sha256`); si
    cambia la propuesta, la descripción o la lista de componentes, deja de ser vigente y hay que
    reevaluar. Sin los orígenes el criterio queda `not_verified` (no se aprueba por ausencia).
  - **Otras exclusiones**, por ser numeración o identificadores: citas numéricas («[12]»), rótulos
    («Tabla 2», «Sección 3.1», «versión 1.2») y el nombre de un autor seguido de año sin paréntesis.
    Un año fuera de una cita («en 2024») sí es una cifra. «1.234» es ambiguo (miles o decimal): vale
    cualquiera de las dos lecturas.
- **Criterio de compuerta.** `imrad_structure` conserva su identificador para no invalidar informes
  guardados; la etiqueta que ve la persona pasa a ser «Estructura del tipo».
- **`article_outline`.** Si la persona escribe una estructura propia, hoy no se exigen secciones
  (`redactor.py`). Con tipo elegido, las secciones del tipo mandan y el esquema libre solo añade
  subsecciones.
- **Propuesta del autor.** Es una clase de documento distinta de las fuentes: entra al contexto
  del Redactor y queda fuera de la recuperación citable (#841).
- **Tabla de estado** (T34.4, `platform/component_status.py`). Se genera sin LLM desde
  `AgentState.components` y se inserta al final del Redactor, antes de la lista de referencias (o
  al final si no la hay), con un título en negrita y no como sección, para no entrar en las reglas
  de estructura del tipo. Es idempotente y sustituye una tabla igual escrita por el modelo. El
  Redactor y el Revisor reciben la lista con su estado en el prompt, no la tabla. El estado por
  defecto `planned` lo fija `RunComponent`; sin lista no hay tabla ni bloque en ningún tipo.
- **Propuesta del autor (T34.10).** Se guarda en el artículo (`proposal_filename`, `proposal_text`, `proposal_uploaded_at`), no en la biblioteca ni en el RAG: sin ficha ni índice no hay camino a `sources`, así que no se cita, no figura en Referencias y no cuenta para `min_sources`. API: `GET|POST|DELETE /api/v1/articles/{id}/proposal` (autor o admin, proyecto activo, mismo límite de 10 MB). Solo `.tex`, `.md` y `.pdf`; otro formato da 415 y un archivo sin texto legible, 400 o 422, con código `proposal_format_unsupported` o `proposal_unreadable`. El Redactor la recibe, delimitada como dato y recortada a 30 000 caracteres, con cualquier tipo. Sirve como material del autor para AC20: con propuesta ya no se exige descripción. Subir otra sustituye a la anterior y anula la lista de componentes; quitarla hace lo mismo. Las tablas y su revisión se anulan en el mismo punto (`author_proposal.clear_confirmations`, T34.8). La primera subida no toca lo que se declaró a mano. Un artículo publicado no cambia su propuesta (409).
- **Tablas del autor (T34.8).** Se extraen **sin modelo** al subir la propuesta (`platform/proposal_tables.py`) y se
  guardan con su revisión en `articles.proposal_tables` (JSON, migración 0025): por tabla, origen, título,
  cabecera y filas, encabezado de la propuesta donde estaba, estado (`pending`, `confirmed`, `discarded`),
  sección, marca «mediciones» y si se corrigió. LaTeX y Markdown se leen con exactitud y nacen
  `confirmed`; una tabla de PDF sale de una heurística sobre el texto con su disposición (racha de al
  menos 3 líneas con celdas separadas por 2 o más espacios) y nace `pending`: **no se usa hasta que la
  confirma**. Lo que no se sabe leer (celdas vacías o combinadas, `\multicolumn`, macros, tablas
  anidadas, filas con distinto número de celdas) queda `readable = false` con su texto original y no se
  puede confirmar hasta corregirla celda a celda; nunca se rehace. Subir otra propuesta o quitarla anula
  todo esto. Un archivo con más de 200 tablas o 20 000 celdas se rechaza al subirlo (422
  `proposal_too_many_tables`) para acotar lo guardado.
- **Inserción (T34.8, `platform/author_tables.py`).** Al componer el borrador, después de las
  comprobaciones de citas y antes de la tabla de estado, el Redactor inserta cada tabla `confirmed` y
  legible al final de la sección elegida (con sus subsecciones), con un título en negrita (el de la
  propuesta, o «Tabla N») y las celdas tal cual (el `|` se escapa; los saltos de línea de una celda pasan
  a espacio). No hay llamada al LLM. Una tabla sin confirmar, sin leer, sin sección elegida, con una
  sección que el tipo no tiene o que el borrador no trae **no se inserta** y se avisa por el registro de
  la ejecución y en `citation_check.author_tables`. Una tabla igual a la del autor que el modelo hubiera
  reproducido se quita para no duplicarla. El Redactor recibe solo el título, las columnas y la sección
  de cada tabla (no las celdas: el texto de la propuesta ya las trae) y la instrucción de no copiarlas.
- **Mediciones (AC18).** La sección que recibe las tablas marcadas «mediciones» se declara en la plantilla
  con `measurements: true` (solo en una sección opcional de origen `author`, una por tipo):
  `preliminary_evidence` en `design_proposal` y `illustrative_evaluation` en `system_description`. Una
  tabla marcada y confirmada va ahí aunque tenga otra sección elegida; si el modelo no escribió la
  sección se crea en su lugar (antes de la siguiente sección que exista). Sin ninguna tabla así usable la
  sección no existe: el prompt pide no escribirla y, si el modelo la escribe, se quita. En un tipo sin
  sección de mediciones (el tipo por defecto) la marca no cambia el destino.
- **Revisión de tablas (T34.8, AC16 y AC22).** Ocurre antes de ejecutar, en la página del artículo, bajo la
  tarjeta de la propuesta: la persona corrige celdas, filas y columnas, descarta, elige la sección del
  tipo donde va (se sugiere la del encabezado bajo el que estaba) y marca «mediciones». API:
  `GET /articles/{id}/proposal/tables?paper_type=` (tablas, recuentos, límites y secciones del tipo),
  `PATCH …/tables/{table_id}` y `POST …/tables/discard`. Se guarda con el artículo y se retoma. Con más de
  20 tablas o 2 000 celdas **sin descartar**, la interfaz lo avisa y la ejecución se rechaza con 422
  (`too_many_tables` / `too_many_cells`, `paper_run.resolve`) hasta descartar las que sobran. La
  propuesta respeta el límite de subida de documentos vigente.
- **Métrica EDD.** `component_status`, determinista: falla una frase que nombra un componente
  `planned` sin una marca de futuro o propuesta de una lista `es`/`en`. Es heurística: detecta el
  caso del dataset, no prueba que no existan otros.
- **Frontend.** Selector de tipo y editor de la lista de componentes en el modal de ejecución, con
  textos en los catálogos es/en.

### Decisiones

- **Mínimo de fuentes.** Cada tipo declara su `min_sources`; si no lo declara, vale el del
  proyecto (3 por defecto). Sigue siendo de la plantilla: el autor no lo baja desde el artículo.
- **Lista de componentes.** Se propone desde la propuesta del autor (#841) y la persona la
  confirma; también puede escribirla a mano.
- **Propuesta de la lista (T34.7).** La hace un modelo por el dispatcher único (`call_llm` con
  `resolve_agent_model`/`resolve_agent_temperature` del agente `components`, temperatura 0,1 si no
  se fija otra), no una heurística: los nombres de componente son texto libre en cualquier idioma y
  formato. El código **acota** lo que devuelve: cada componente trae una cita que debe aparecer
  literalmente (salvo mayúsculas y espacios) en la propuesta, o se descarta y se cuenta;
  `implemented` solo con esa cita y cualquier otro valor queda `planned`; nombres de 1 a 200
  caracteres, sin duplicados, máximo 50. La cita es una comprobación de que el componente existe en
  el texto, no de que el estado sea cierto: por eso la interfaz muestra la cita junto a cada
  componente y avisa de que revise el estado. La propuesta del autor va delimitada como dato y
  recortada a 30 000 caracteres. API (autor o admin, proyecto activo, solo artículos cuyo tipo
  guardado es propio y no el por defecto):
  `POST /api/v1/articles/{id}/components/propose` **no guarda nada** y devuelve
  `{components, dropped, truncated, reason, based_on}`; si el modelo falla responde 200 con la lista
  vacía y `reason` (`model_unavailable`, `invalid_output`, `no_components`), así que no bloquea nada;
  `PUT .../components` es lo único que escribe `articles.components` (lo confirma o corrige la
  persona) y, si trae `based_on` y la propuesta cambió entretanto, da 409 `proposal_changed`;
  `GET .../components` devuelve la lista vigente y los límites. Sin propuesta, 409
  `proposal_missing`; con un tipo sin componentes, 409 `type_without_components`; una lista vacía
  con un tipo que la exige, 422 `components_required`. Una ejecución solo usa `articles.components`
  o lo que la petición manda explícitamente, nunca una propuesta; subir otra propuesta o quitarla
  anula la lista confirmada (T34.10). La interfaz es una sección dentro de la tarjeta «Propuesta del
  autor» (`ComponentsFromProposal.jsx`), que reutiliza el editor de lista del modal
  (`ComponentListEditor.jsx`). Límite conocido: el modal de ejecución crea el artículo al lanzar y
  el tipo se elige ahí, así que la lista propuesta se ofrece sobre un artículo ya creado cuyo tipo la
  usa; no hay forma de cambiar el tipo desde la página del artículo.
- **Cambio de tipo.** El tipo de un artículo ya redactado solo cambia reejecutando el pipeline,
  y eso anula la aprobación.
- **Interfaz del modal (T34.5).** Los tipos salen de `GET /api/v1/flows/paper-types`, que lee
  `paper_types` del proyecto activo (lista vacía si no declara); el modal no nombra ningún tipo.
  El selector aparece solo con más de un tipo. La lista de componentes se ofrece con los tipos
  distintos del por defecto; el que declara `requires_components` la exige y todo tipo propio
  exige descripción. Se comprueba **antes** de crear el artículo, así que sin lista no hay
  artículo ni ejecución (AC8); el 422 del servidor queda como red de seguridad y las pantallas de
  ejecución lo explican. Los límites (50 componentes, 200 caracteres) los sirve esa misma
  respuesta. El tipo y la lista se recuerdan con lo último escrito, por persona y proyecto.
  El nombre del tipo es el de la plantilla y no se traduce.
- **Oferta de candidatos (T34.5).** El evento `coverage_gap` se pinta en las dos pantallas con
  stream. Buscar es una acción de la persona sobre las consultas de cada sección y solo crea
  candidatos en la biblioteca; aceptarlos se hace en Documentos y para que cuenten hay que
  reejecutar. El aviso viaja por SSE y no se guarda: al salir de la pantalla el panel se pierde y
  queda lo que lista el informe de la compuerta.

## 5. Riesgos y mitigaciones

| Riesgo | Impacto | Mitigación |
|--------|---------|------------|
| Un modelo local sigue describiendo lo planificado como hecho | El paper miente sobre el producto | Tabla determinista (AC7), dataset de regresión (AC11) y #842; la aprobación humana sigue siendo obligatoria |
| Un tipo se usa para eludir la exigencia de resultados | Publicación de un estudio sin datos | El tipo figura en el informe de la compuerta y en el manuscrito (AC6) |
| Los artículos previos cambian de veredicto al reevaluarse | Aprobaciones invalidadas | Tipo por defecto idéntico al actual (AC3) |
| Componentes y propuesta como entrada no confiable | Inyección de instrucciones | Se tratan como dato delimitado, con límites de tamaño; la tabla se escapa al exportar |
| La extracción de tablas de un PDF mezcla o pierde celdas | Cifras erróneas copiadas como exactas | Revisión y confirmación obligatorias antes de usarlas (AC16) |
| La comprobación de cifras marca como inventadas versiones o nombres | Bloqueos falsos | Exclusiones de AC17 con tests; la persona puede corregir la frase o citar la fuente |

Seguridad y datos: no abre egress nuevo; el descubrimiento sigue por `safe_get` (SPEC-024). La
lista de componentes, las tablas extraídas y sus correcciones son contenido del autor y siguen la
retención del artículo; se borran con él.

## 6. Plan de pruebas

| AC | Validación |
|----|------------|
| AC1 | Unitarios de carga de plantilla, válidas e inválidas |
| AC2, AC3, AC8 | Integración de la API de ejecución y de reanudación; test de migración |
| AC4, AC5, AC6 | Unitarios de la compuerta y de `required_sections` por tipo, incluida una propuesta con «Resultados» y con «Results» que debe bloquear |
| AC7 | Unitario de la composición: la tabla coincide con la lista y no hay llamada al LLM |
| AC9, AC10 | Unitarios de sub-preguntas y cobertura, con LLM y RAG simulados |
| AC11 | `python -m evals.agent_behavior.gate` |
| AC12 | Unitarios de la abstención con y sin mínimo por tipo |
| AC13 | Integración: edición sin cambio de tipo y reejecución que anula la aprobación |
| AC14 | Unitario de la propuesta de lista (LLM simulado) e integración de la confirmación |
| AC15 | Unitario de la composición: celdas idénticas a las de la propuesta, sin llamada al LLM, y aviso ante una tabla ilegible |
| AC16 | Unitarios de extracción por formato con un PDF de ejemplo; integración: sin confirmación no se usa la tabla |
| AC17 | Unitarios del criterio: cifra con origen, sin origen, cada exclusión y cada normalización |
| AC18 | Unitarios de la composición con y sin tablas de mediciones |
| AC19 | Unitarios del prompt del Revisor por tipo |
| AC20 | Unitarios del contexto del Redactor por origen de sección; integración: sin propuesta ni descripción no se lanza |
| AC21 | Integración de subida por formato; unitarios: la propuesta no se cita ni cuenta para el mínimo |
| AC22 | Integración de la API (422) y de los límites de tablas |

Manual: generar la propuesta de OPAAS con cada tipo nuevo y comparar con el paper original.

## 7. Impacto operativo / observabilidad

- Una migración; reversible con `alembic downgrade -1`.
- La traza de la ejecución registra el tipo.
- Sin `paper_types` en la plantilla no cambia nada, así que se puede desplegar por proyecto.
- Toca prompts de agentes: aplica la DoR de evaluación (`docs/governance/edd-discipline.md`).
  Los datasets de AC11 corren en `replay`; la CI no exige `live`.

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
    acceptance: [AC2, AC3, AC8, AC13, AC22]
  - id: T34.3
    title: Secciones, sub-preguntas y compuerta según el tipo
    sev: high
    depends_on: [T34.2]
    acceptance: [AC4, AC5, AC6, AC9, AC10, AC12, AC20]
  - id: T34.4
    title: Tabla determinista de estado de implementación
    sev: high
    depends_on: [T34.2]
    acceptance: [AC7]
  - id: T34.5
    title: Selector de tipo, editor de componentes y oferta de candidatos en la interfaz
    sev: medium
    depends_on: [T34.2, T34.3]
    acceptance: [AC2, AC8, AC10]
  - id: T34.10
    title: Subir la propuesta del autor y marcarla como tal, sin que se cite (resuelve 841)
    sev: high
    depends_on: [T34.2]
    acceptance: [AC21]
  - id: T34.7
    title: Proponer la lista de componentes desde la propuesta del autor y confirmarla
    sev: medium
    depends_on: [T34.4, T34.5, T34.10]
    acceptance: [AC14]
  - id: T34.8
    title: Extraer las tablas de la propuesta, revisarlas en la interfaz e insertarlas sin pasar por el modelo
    sev: high
    depends_on: [T34.4, T34.5, T34.10]
    acceptance: [AC15, AC16, AC18, AC22]
  - id: T34.9
    title: Criterio de compuerta para cifras sin origen en propuesta y descripción de sistema
    sev: high
    depends_on: [T34.3, T34.10]
    acceptance: [AC17]
  - id: T34.6
    title: Perfiles, prompts y datasets EDD de los dos tipos nuevos
    sev: high
    depends_on: [T34.3, T34.4, T34.10]
    acceptance: [AC4, AC5, AC11, AC19, AC20]
```
