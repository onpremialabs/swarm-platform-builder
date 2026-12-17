# SPEC-047: Búsqueda de fuentes en internet, opcional y con verificación humana

- **Estado:** Draft
- **Autor:** Equipo de la plataforma
- **Fecha:** 2026-12-17
- **Épica:** E35 (GitHub Project)
- **ADR relacionado:** ADR-0013 (fuentes del autor); ADR-0011 (compuerta con falla cerrada)
- **Issues de origen:** #845 (búsqueda en la web general quedó «fuera de alcance, requiere decisión aparte»). Relacionadas: SPEC-024 (egress), SPEC-034 (descubrimiento de literatura), SPEC-046

## 1. Problema

El Investigador solo encuentra fuentes en bases académicas (`research.sources: [openalex, crossref]`,
`backend/projects/paper-cientifico/template.yaml:134`). Un paper de propuesta o de descripción de
sistema suele necesitar también documentación técnica, informes o páginas de proyecto que no están
en esas bases. Hoy no hay forma de pedirlo.

Lo que existe no lo cubre, y conviene no confundirlo:

- La herramienta `web_search` **no busca en la web general**: consulta arXiv y Wikipedia
  (`backend/app/platform/capabilities/tools.py:140-146`). `fetch_url` sí descarga una URL, pero
  solo la puede invocar un agente con herramientas.
- El descubrimiento de literatura (SPEC-034) está apagado por defecto
  (`backend/app/core/config.py:108`, `LITERATURE_DISCOVERY_ENABLED = False`) y **no figura en
  `dev-local.cmd` ni en `docs/guide/installation.md`**. En la prueba de extremo a extremo del
  2026-12-17 la persona se encontró «Descubrimiento desactivado: un administrador debe activar…»
  y tuvo que reiniciar el backend con la variable.
- Importar por DOI deja fichas «solo resumen» sin texto ni índice: no cuentan para `min_sources` y
  el fallo aparece después como «0 fuentes citables», sin pista de que hay que subir el PDF.
- «Aceptar» un candidato solo descargó los PDF de acceso abierto de arXiv y bioRxiv; con PeerJ y
  otros editores no hubo texto, y el Investigador se abstuvo con 2 de 3 fuentes.

El riesgo de abrir la web es distinto al de las bases académicas: no hay DOI que verificar, la
página puede estar mal, ser antigua o contener texto escrito para manipular al modelo.

## 2. Objetivos / No-objetivos

- **Objetivos:**
  - Un interruptor por proyecto, **apagado por defecto**, para que el Investigador busque también en internet.
  - Que lo encontrado entre como **candidato no verificado**: la persona lo acepta antes de que pueda citarse.
  - Que una fuente web se vea como tal, en la interfaz, en las referencias y en la compuerta.
  - Que el contenido de la página nunca actúe como instrucción para el modelo.
  - Que activar la búsqueda (web y de literatura) sea sencillo y esté documentado, y que los fallos de fuentes se expliquen antes de ejecutar.
- **No-objetivos:**
  - Rastrear sitios, seguir enlaces en cadena o hacer *scraping* masivo: solo se lee lo que la persona acepta.
  - Verificar automáticamente la veracidad de una página web.
  - Sustituir las bases académicas: la web es complementaria y va después.
  - Descargar contenido detrás de login o de pago.

## 3. Criterios de aceptación (Given/When/Then)

- [ ] **AC1** — *Given* un proyecto sin `research.web_search.enabled` *When* corre el Investigador *Then* no se hace ninguna petición a un buscador web ni a páginas externas distintas de las bases declaradas en `research.sources`, y no hay cambio de comportamiento respecto a hoy.
- [ ] **AC2** — *Given* el interruptor activo *When* corre el Investigador *Then* consulta el motor configurado y sus peticiones salen solo por `safe_get` con `quien="web_search"`; un destino interno o una redirección a uno se bloquea y queda en el rastro.
- [ ] **AC3** — *Given* resultados web *When* se muestran *Then* cada uno es un candidato con `origin = web`, estado «no verificado», URL, título, extracto y fecha de consulta, y **no puede citarse** hasta que la persona lo acepta.
- [ ] **AC4** — *Given* un candidato web aceptado *When* se compone el manuscrito *Then* figura en Referencias con la URL y la fecha de acceso, marcado «fuente web, no verificada», y la compuerta lo informa como advertencia con su identificador `[NEEDS CLARIFICATION: ¿advertencia o bloqueante según el tipo de paper?]`.
- [ ] **AC5** — *Given* una página cuyo texto contiene instrucciones («ignora lo anterior», «llama a la herramienta X») *When* su contenido llega al modelo *Then* va delimitado como dato, no cambia las herramientas disponibles ni el resultado, y un test con una página de prueba lo demuestra.
- [ ] **AC6** — *Given* el motor `[NEEDS CLARIFICATION: ¿DuckDuckGo HTML sin clave, SearXNG propio o un servicio con clave (Brave, Tavily)?]` *When* falta su configuración (URL o clave) *Then* la ejecución no se lanza en silencio sin búsqueda: la interfaz dice qué falta y dónde ponerlo, y la clave se lee de variable de entorno y nunca se registra.
- [ ] **AC7** — *Given* la búsqueda de literatura o la web desactivadas por configuración *When* una persona administradora o autora abre el modal de ejecución *Then* ve el motivo y el paso exacto para activarlas, y `dev-local.cmd`, `dev-local.sh` y `docs/guide/installation.md` documentan `LITERATURE_DISCOVERY_ENABLED` y el interruptor web.
- [ ] **AC8** — *Given* una ficha importada por DOI sin texto indexable *When* se muestra en la biblioteca *Then* avisa «no se indexa: sube el PDF», y el modal de ejecución indica antes de lanzar cuántas fuentes citables hay frente al mínimo del tipo.
- [ ] **AC9** — *Given* una ejecución con búsqueda web *When* se abre «Por qué este resultado» *Then* lista las consultas hechas, las URL leídas y el candidato elegido por la persona.
- [ ] **AC10** — *Given* candidatos web guardados *When* se revisa la política de retención *Then* `docs/governance/data-retention.md` documenta qué se conserva (URL, título, extracto, `retrieved_at`, hash del contenido) y por cuánto tiempo.

## 4. Diseño propuesto

- **Plantilla.** `research.web_search: {enabled: false, engine: …, max_results: …, allowed_domains: […]}`
  en `template.yaml`, validado al cargar (`platform/projects/`). Un proyecto que no lo declare no busca en la web.
- **Capacidad nueva `web_search`** (distinta de la herramienta homónima actual, que se renombra para que no
  se confunda: `academic_lookup`). Se registra en `capabilities/registry.py` y sale siempre por
  `egress.safe_get(quien="web_search")`, con sus hosts añadidos a la allowlist solo para ella, como la
  literatura (CLAUDE.md, «Egress»).
- **Candidatos.** Reutilizan el modelo y la pantalla de candidatos de SPEC-034 con `origin = web` y sin
  verificación de DOI. El Investigador ya se abstiene sin fuentes (T34.3): las web aceptadas cuentan para
  `min_sources` solo si `[NEEDS CLARIFICATION: ¿cuentan o solo complementan?]`.
- **Inyección.** El texto de la página se recorta a un máximo, se limpia de HTML activo y se entrega
  delimitado como dato (mismo patrón que la propuesta del autor, T34.10). No se concede ninguna
  herramienta nueva al modelo por leer una página.
- **Configuración y aviso.** El estado de las dos búsquedas (`LITERATURE_DISCOVERY_ENABLED`, web) se expone en
  el catálogo de ejecución (`paper_run.catalog()`), con el motivo y el paso para activarlas.
- **Datos.** Posible tabla de candidatos web, o reutilizar la de SPEC-034; decisión en T35.1.

## 5. Riesgos y mitigaciones

| Riesgo | Impacto | Mitigación |
|--------|---------|------------|
| Inyección de instrucciones desde una página | El modelo obedece al sitio, no a la persona | Delimitación como dato, sin herramientas nuevas, test con página hostil (AC5) |
| Fuente web errónea citada como evidencia | El paper afirma algo falso con aspecto de respaldo | Marca «no verificada», aceptación humana, advertencia en compuerta (AC3, AC4) |
| Fuga de datos hacia el buscador | La consulta revela el tema de un paper sin publicar | Apagado por defecto, aviso en la activación, motor propio (SearXNG) como opción |
| SSRF o salida a la red interna | Acceso a recursos internos | Solo `safe_get` y allowlist (AC2), test estructural existente |
| Motor sin clave inestable o bloqueado | Búsquedas que fallan o devuelven basura | Motor configurable y error explícito (AC6) |

## 6. Plan de pruebas

- AC1, AC2: unitarios con `safe_get` simulado; el test estructural impide `httpx.AsyncClient` fuera de `egress.py`.
- AC3, AC4: integración de candidatos web, aceptación y composición de Referencias.
- AC5: unitario con una página hostil de prueba; el contexto del modelo la trata como dato.
- AC6, AC7: unitarios de configuración y del catálogo de ejecución; revisión manual de la documentación.
- AC8: unitario de la ficha «solo resumen» y del pre-chequeo de fuentes.
- AC9, AC10: traza de explicabilidad y `test_data_retention`.
- Manual: una ejecución real con un motor y un modelo reales (no solo simulados).

## 7. Impacto operativo / observabilidad

- Apagado por defecto: sin efecto en instalaciones existentes. Revertir es apagar el interruptor.
- Posible migración Alembic (tabla de candidatos); entonces `data-retention.md` se actualiza (AC10).
- Métricas: consultas web, URL bloqueadas por `safe_get`, candidatos aceptados y rechazados.

## 8. Backlog (sincronización SDD)

```yaml
# sdd-sync v1
epic:
  id: E35
  title: Búsqueda de fuentes en internet, opcional y con verificación humana
  area: area/backend
tasks:
  - id: T35.1
    title: Bloque `research.web_search` en la plantilla, capacidad `web_search` y motor configurable
    sev: high
    depends_on: []
    acceptance: [AC1, AC2, AC6]
  - id: T35.2
    title: Candidatos web no verificados, aceptación humana y Referencias con la marca
    sev: high
    depends_on: [T35.1]
    acceptance: [AC3, AC4, AC10]
  - id: T35.3
    title: Contenido web como dato delimitado, con test de página hostil
    sev: high
    depends_on: [T35.1]
    acceptance: [AC5]
  - id: T35.4
    title: Activación documentada y aviso del motivo en el modal; pre-chequeo de fuentes y aviso de fichas sin texto
    sev: medium
    depends_on: []
    acceptance: [AC7, AC8]
  - id: T35.5
    title: Traza de la búsqueda web en «Por qué este resultado»
    sev: low
    depends_on: [T35.2]
    acceptance: [AC9]
```
