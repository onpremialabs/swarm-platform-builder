# Política de retención de datos y PII

- **Estado:** vigente
- **Spec:** [SPEC-020](../specs/SPEC-020-governance-supply-chain.md) — **AC5**
- **Épica:** E6 (Gobernanza y Calidad)
- **Última revisión:** 2026-08-30

Qué guarda la plataforma, cuánto tiempo y cómo se purga. Las ventanas viven en
`backend/app/core/config.py` (`RETENTION_*`) y se aplican con
`python -m app.platform.retention`.

> Este documento y esa configuración tienen que ir juntos. Cambiar una ventana sin
> actualizar aquí deja la política mintiendo, que es peor que no tenerla.

## 1. Qué se guarda

### 1.1 Contenido y configuración — **no caduca**

| Conjunto | Contiene | PII |
|---|---|---|
| `users` | correo, nombre, hash de contraseña, rol | **Sí** |
| `projects`, `agent_profiles`, `saved_flows`, `project_templates` | configuración de la plataforma | No |
| `articles` | título, cuerpo, resumen, autores, HTML maquetado, tipo de paper, descripción de la ejecución, lista de componentes, propuesta del autor —nombre, texto y fecha— y las tablas extraídas de ella con la revisión de la persona —celdas, sección, estado— (SPEC-046); la ficha del estudio —tipo de estudio, guía de reporte, pregunta— (SPEC-033); se borran con el artículo | Nombres de autor |
| `article_results_items` | datos de resultados que sube el autor (SPEC-033): una fila por tabla o métrica con su identificador estable, el contenido ya extraído, su huella SHA-256 y el nombre y huella del fichero de origen (el fichero no se guarda) | Posible (datos del estudio, pueden ser sensibles) | **Sin ventana**: se borra con el artículo (`CASCADE`); es el origen que la compuerta cita, no un registro de actividad | — |
| `library_documents` | biblioteca de investigación: DOI, título, autores, año, revista, estado de curación y de verificación (SPEC-034) | Nombres de autor; referencia a quien lo añadió |
| `user_project_access` | qué usuario accede a qué proyecto | Referencia |
| Figuras (`backend/app/.assets/`) | imágenes subidas a los artículos | Posible |

**No se purgan por antigüedad, y es deliberado.** Son el producto, no su rastro:
borrarlos por edad destruiría el trabajo de alguien. Se eliminan por decisión
explícita de su propietario, no por un proceso automático.

### 1.2 Registro y rastro — **caduca**

| Conjunto | Contiene | PII | Ventana | Ajuste |
|---|---|---|---|---|
| `audit_log` | actor, acción, objetivo, **IP**, correo enmascarado | **Sí** (IP) | **365 días** | `RETENTION_AUDIT_LOG_DAYS` |
| `agent_runs` | entrada y salida de cada ejecución del pipeline | Posible | **90 días** | `RETENTION_AGENT_RUNS_DAYS` |
| `agent_run_steps` | traza de explicabilidad: paso a paso de cada ejecución | Posible | **90 días** | `RETENTION_AGENT_RUN_STEPS_DAYS` |
| `publication_gate_reports` | informe de la compuerta de publicación: evidencia por criterio (la de cifras sin origen cita la frase del manuscrito donde está la cifra), huella del texto y de los orígenes de las cifras, y fuentes resueltas (títulos y autores de las referencias) | Nombres de autor | **90 días**, solo de artículos no publicados | `RETENTION_GATE_REPORTS_DAYS` |
| `citation_links` | mapa cita→fragmento por versión del texto (SPEC-035): frase citada, documento, página, extracto y huella, estado y confirmación manual (quién y cuándo) | Referencia (usuario que confirma) | **90 días**, solo de artículos no publicados | `RETENTION_CITATION_LINKS_DAYS` |
| `search_logs` | registro de búsqueda bibliográfica (SPEC-034): cadena de búsqueda, bases, filtros, recuentos y fecha de corte | Posible (la cadena la escribe el autor) | **365 días**, salvo las de artículos publicados | `RETENTION_SEARCH_LOGS_DAYS` |
| `context_conversations` | diálogo del agente conversacional de contexto (SPEC-043): cada turno con rol, texto libre de la persona, modelo y fecha, y el contexto estructurado validado | Posible (texto libre de la persona) | **30 días** desde el último turno | `RETENTION_CONTEXT_CONVERSATIONS_DAYS` |
| `agent_plans` | plan de agentes de un artículo (SPEC-043): propuesta, resumen del contexto **sin datos personales**, modelo, resultado de cada regla de validación, preguntas, cada edición (diff, quién y cuándo), quién aprobó y cuándo, y cada lanzamiento por `plan_id` (quién, cuándo, secuencia ejecutada, modelos, si se ignoró la secuencia del cliente y, si se negó, el motivo por regla) | Referencia (usuarios que editan y aprueban) | **90 días**, solo de artículos no publicados | `RETENTION_AGENT_PLANS_DAYS` |
| `project_designs` | generación de un proyecto (SPEC-045): lo que pidió la persona y cada turno del diálogo (**texto libre**), sus respuestas de riesgo, la propuesta del modelo, cada cambio (diff, quién y cuándo), modelo, versión de catálogo y quién aprobó y cuándo | Posible (texto libre) y referencia a usuarios | **90 días**, solo los que no tienen un proyecto detrás | `RETENTION_PROJECT_DESIGNS_DAYS` |
| `flow_checkpoints` | estado intermedio para reanudar un pipeline | Posible | **30 días** | `RETENTION_CHECKPOINTS_DAYS` |
| `notifications` (leídas) | avisos en la aplicación | Referencia | **90 días** | `RETENTION_NOTIFICATIONS_DAYS` |
| Figuras huérfanas | imágenes que ningún artículo referencia | Posible | **30 días** | `RETENTION_ORPHAN_ASSETS_DAYS` |

Por qué esas ventanas:

- **`audit_log`, 365 días.** Es evidencia de seguridad: una investigación de
  incidente suele mirar meses atrás, y la IP es el dato que lo hace útil. Un año es
  el equilibrio habitual entre poder investigar y no acumular direcciones IP
  indefinidamente.
- **`agent_runs`, 90 días.** Guarda literalmente lo que el usuario escribió y lo que
  el modelo respondió. Es lo más sensible que hay fuera de `users`, y su valor
  —depurar una ejecución, revisar consumo— se agota en semanas.
- **`agent_run_steps`, 90 días.** La traza de explicabilidad (SPEC-014/T9.1)
  describe **las mismas ejecuciones** que `agent_runs` y con el mismo nivel de
  detalle: guarda el texto que produjo cada agente y un resumen de su entrada.
  Darle una ventana más larga alargaría por la puerta de atrás la retención de lo
  que el usuario escribió, así que va a la par. Guarda **resúmenes recortados**
  (4.000 caracteres) y no los prompts completos: la traza explica una ejecución,
  no es un segundo almacén del artículo.
  Desde SPEC-034/T22.7 cada paso lleva también `searches`: un **resumen** de las
  búsquedas bibliográficas que hizo (cadena, bases, estado y recuentos, con el
  `search_id` del registro completo). Sigue la ventana de 90 días de la traza; el
  registro completo vive en `search_logs` y se rige por su propia ventana.
- **`publication_gate_reports`, 90 días y solo si el artículo no está publicado**
  (SPEC-032/AC16). El informe es la evidencia de por qué un texto se aprobó o se
  bloqueó, así que **no caduca mientras exista un artículo `published`** que lo
  necesite; los de borradores, rechazados o en revisión caducan a la par que las
  ejecuciones del pipeline (`agent_runs`), que es de donde sale la evidencia. Se
  borran además en cascada con el artículo. Contienen títulos y autores de las
  referencias, nunca el texto del manuscrito.
- **`context_conversations`, 30 días desde el último turno** (SPEC-043/T31.9). Guarda
  lo que la persona escribió al agente de contexto, así que es texto libre y se purga por
  inactividad, también con el artículo publicado: lo que sobrevive a la conversación es el
  contexto validado que se entrega al planificador, no el diálogo. Se borra en cascada con
  el artículo. Es distinta de la **caducidad de la conversación**
  (`planner.context_ttl_minutes` en `template.yaml`, 60 por defecto), que solo cierra un
  diálogo abierto sin respuesta; los mensajes no salen hacia ningún servicio que no sea el
  proveedor de LLM configurado.
- **`agent_plans`, 90 días y solo si el artículo no está publicado** (SPEC-043/T31.4).
  Es la traza de por qué un plan se propuso, se editó y se aprobó, y de quién lo hizo, así
  que no caduca mientras exista un artículo `published`; los de borradores caducan a la par
  que las ejecuciones. No guarda el diálogo de contexto (eso es `context_conversations`):
  solo un resumen estructurado —enfoque, palabras clave, formato y las *preguntas* hechas,
  nunca las respuestas literales— con correos y teléfonos enmascarados. Se borra en cascada
  con el artículo; las referencias a usuarios pasan a nulo si la persona se borra.
  Desde T31.5 la columna `launches` de la misma fila registra cada intento de ejecutar el
  plan (lanzado o negado con su regla); no añade tabla ni ventana nueva: caduca con la fila.
  La ejecución (`agent_runs.input_payload`) lleva el `plan_id` que la lanzó.
- **`project_designs`, 90 días y solo si no hay un proyecto detrás** (SPEC-045/T33.6).
  Es la traza de cómo se generó un proyecto —qué se pidió, qué propuso el modelo, qué
  cambió la persona y quién lo aprobó—, así que no caduca mientras el proyecto exista. Las
  propuestas sin aprobar y las de proyectos borrados caducan desde su último cambio. Las
  referencias a usuarios pasan a nulo si la persona se borra.
- **`citation_links`, 90 días y solo si el artículo no está publicado**
  (SPEC-035/T23.2). Es la evidencia de qué fragmento respalda cada cita de cada
  versión del texto, así que no caduca mientras exista un artículo `published` que
  la necesite; las versiones de borradores caducan a la par que los informes de la
  compuerta y se borran en cascada con el artículo. Guarda la frase citada y el
  extracto **recortados** (1.000 y 2.000 caracteres), nunca el manuscrito entero, y
  la referencia de quien confirmó una cita, que pasa a nulo si esa persona se borra.
- **`search_logs`, 365 días y no caduca si el artículo está publicado**
  (SPEC-034/AC6). Es el registro que permite declarar y reproducir la búsqueda en el
  apartado de métodos, y un artículo se escribe a lo largo de meses, así que una
  ventana de 90 días lo borraría antes de que sirva; un año cubre un ciclo de
  redacción y revisión sin acumularlo indefinidamente. Si el artículo se publica,
  el registro es parte de su método y se conserva mientras exista; las búsquedas sin
  artículo o de borradores caducan. Guarda la **cadena de búsqueda** que el autor
  escribió —que es lo que se envía a las bases— y nunca el texto del manuscrito ni
  claves de API ni las cabeceras ni el correo de contacto configurado: de los errores
  de una base solo se guarda una etiqueta cerrada (`error_kind`), no el mensaje. El
  registro sale en la exportación JSONL de la traza (`type=search`) y en la lectura
  de la traza, sin el identificador de quien buscó.
- **`library_documents` no caduca**: es contenido del producto (la biblioteca de
  investigación del proyecto: DOI, autores, año, revista, estado de curación y de
  verificación). Se elimina por decisión de su autor o en cascada con el proyecto, y
  guarda quién lo añadió y quién aportó un DOI a mano (referencia a `users`).
- **`flow_checkpoints`, 30 días.** Son puntos de reanudación. Un checkpoint de hace
  un mes ya no se va a reanudar; solo ocupa y conserva borradores.
- **`notifications`, 90 días, solo las leídas.** Una notificación **sin leer** sigue
  pendiente de alguien por vieja que sea, así que nunca caduca.
- **Figuras huérfanas, 30 días.** Una figura recién subida todavía no aparece en
  ningún cuerpo —el usuario aún no ha pegado la referencia—, así que purgar por
  «huérfana» sin margen borraría justo lo que se acaba de subir.

### 1.3 Logs de aplicación

Los logs estructurados (SPEC-019/T5.1) salen por `stdout` y **no los retiene la
aplicación**: su ciclo de vida es el del recolector de logs del despliegue. Llevan
`request_id`, correos **enmascarados** e IPs. Configurar ahí una retención
equivalente a la del `audit_log` es responsabilidad del operador; la aplicación no
puede imponerla.

## 2. Minimización aplicada

Decisiones ya tomadas en el código, no aspiraciones:

- **Los correos se enmascaran** (`a***@dominio.com`) tanto en los logs de auth como
  en el `audit_log`. En un intento de login fallido lo único disponible es el correo
  **tecleado**, que puede ni existir: guardarlo entero convertiría la tabla en un
  listado de direcciones.
- **El `audit_log` no tiene clave ajena a `users`**: guarda el UUID del actor, que
  identifica sin arrastrar datos personales.
- **No se guarda nunca la contraseña intentada**, ni siquiera enmascarada.
- **A Crossref, OpenAlex y DataCite solo salen metadatos de referencias** (SPEC-032/AC16): DOI, o
  título y autores de una referencia ya citada, por la puerta `platform/egress.py`. **Nunca
  el texto del manuscrito**, que puede ser inédito. Los dos hosts se añaden a
  `EGRESS_ALLOWED_DOMAINS` solo para la compuerta; la herramienta `fetch_url` del modelo
  no los gana. El `User-Agent` lleva un correo de contacto de configuración
  (`PUBLICATION_GATE_CONTACT_EMAIL`), no del repositorio. Revisar las condiciones de uso
  de ambos servicios antes de enviar títulos de trabajos no publicados (FW §20.7).
- **Retractaciones (SPEC-035/T23.5)**: la compuerta consulta Crossref (`/works/<DOI>`, campo `updated-by`) solo con el DOI de cada referencia, por `safe_get(quien="publication_gate")` —mismos hosts ya abiertos a la compuerta—. No hay tabla nueva ni caché persistente: los avisos (tipo, DOI del aviso, fecha) viajan en la evidencia del informe de compuerta (`publication_gate_reports.criteria`), con su retención. Si Crossref falla se guarda un código fijo (`crossref_unavailable`), nunca el texto de la excepción, que puede llevar la URL consultada.
- **A las bases bibliográficas del descubrimiento (OpenAlex, Crossref, Semantic Scholar, arXiv,
  PubMed) solo sale la cadena de búsqueda** (SPEC-034/T22.1): la consulta se limita a 300
  caracteres y se rechaza si parece un texto, así que ni el manuscrito ni datos de la persona
  usuaria viajan a terceros. Salen por `safe_get(quien="literature_discovery")`; con
  `EGRESS_ALLOWED_DOMAINS` definida, sus hosts se añaden solo para esa capacidad. El `User-Agent`
  es genérico y el correo de contacto, si lo hay, es `LITERATURE_CONTACT_EMAIL` (nunca el de la
  persona usuaria). El registro persistente de la búsqueda es T22.7.
  **Al verificar los candidatos** (T22.2) se envía a Crossref, OpenAlex y DataCite (mismo
  `quien`) el DOI —o título y autores— del candidato que la propia base devolvió: metadatos
  publicados, no del manuscrito. DataCite se abre a esta capacidad por los DOI de arXiv.
- **Las claves de API no se versionan ni se exponen**: `ANTHROPIC_API_KEY` se
  inyecta por entorno y la interfaz solo informa de si está presente.

## 3. Cómo se purga

```bash
cd backend
python -m app.platform.retention            # simula: cuenta y no borra nada
python -m app.platform.retention --apply    # ejecuta la purga
```

**La simulación es el modo por defecto** a propósito: una purga es irreversible y se
ejecuta sobre producción, así que el comando corto tiene que ser el que no destruye.

Para **conservar** un conjunto —una obligación legal, una investigación abierta— se
pone su ventana a `0`, que desactiva su purga; el informe lo indica explícitamente
en lugar de callarlo.

Ejemplo (`backend/config.yaml`, o por variable de entorno):

```yaml
retention:
  audit_log_days: 365
  agent_runs_days: 90
  agent_run_steps_days: 90
  gate_reports_days: 90
  citation_links_days: 90
  context_conversations_days: 30
  agent_plans_days: 90
  project_designs_days: 90
  search_logs_days: 365
  checkpoints_days: 30
  notifications_days: 90
  orphan_assets_days: 30
```

No hay endpoint HTTP de purga, y no es un olvido: borrar en masa no debe estar a
una llamada de distancia. El `audit_log` es además **solo de lectura** por API.

### Programarla

La purga no se ejecuta sola. Conviene lanzarla periódicamente —cron diario o
semanal en el entorno de despliegue— **empezando en modo simulación** hasta ver
volúmenes razonables en el informe.

## 4. Lo que esta política todavía no cubre

Dicho explícitamente, para que no se confunda con estar resuelto:

- **Derecho de supresión de una persona concreta.** No hay un «borra todo lo de este
  usuario». Requiere decisiones de producto que no corresponden a esta tarea: qué
  pasa con los artículos que escribió, con las publicaciones ya hechas y con las
  entradas de auditoría que le nombran (borrarlas destruiría el rastro que justifica
  tener auditoría).
- **Vectores en Qdrant.** Los documentos indexados para RAG se borran uno a uno
  desde la aplicación —y ese borrado **sí** queda auditado (T6.4)—, pero no caducan
  por antigüedad.
- **Copias de seguridad.** Purgar la base no purga sus backups. Alinear ambas
  retenciones es responsabilidad del operador.
- **Retención de los logs de aplicación**, por lo dicho en §1.3.
