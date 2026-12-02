# SPEC-039: Exportación del manuscrito y plantilla «Paper científico»

- **Estado:** Ready
- **Autor:** Equipo de plataforma (borrador asistido)
- **Fecha:** 2026-11-22
- **Épica:** E27 (GitHub Project)
- **ADR relacionado:** [SPEC-022](SPEC-022-editable-paper-output.md) (maquetación HTML) · [SPEC-013](SPEC-013-structural-refactor-project-independence.md) (plantillas de proyecto) · [SPEC-033](SPEC-033-paper-brief-and-author-data.md) (brief) · [SPEC-044](SPEC-044-latex-export-lossless-formatter.md) (primera rebanada: `.tex`, `.bib`, PDF; [ADR-0014](../adr/0014-motor-tex-compilacion-pdf.md))
- **Severidad:** 🟡

> **Origen.** Análisis del 2026-11-22; PaperOrchestra entrega LaTeX y PDF con la
> plantilla del congreso. Pasa a `Ready` por instrucción del equipo;
> `/speckit-clarify` y `/speckit-checklist` pendientes (no bloqueantes).
>
> **Enmienda 2026-12-01.** [SPEC-044](SPEC-044-latex-export-lossless-formatter.md) (E32) se
> implementó después de esta spec y entregó una primera rebanada de la exportación: `.tex`,
> `.bib` y PDF opcional. Esta spec conserva **lo que SPEC-044 no cubre** (ver Clarifications).

## Clarifications

### Session 2026-12-01

- Q: SPEC-044 entregó un exportador LaTeX y la compilación a PDF antes de que se implementara
  esta spec, y las dos se solapan. ¿Cómo se reparten? → A: **SPEC-044 es la primera rebanada de
  esta spec** (opción A). Esta spec ya no repite lo entregado y se ciñe a lo que falta:
  - **Cubierto por SPEC-044:** el exportador LaTeX y su escape (T27.1 en lo esencial), el `.bib`
    (T27.2 a medias) y la compilación a PDF en el servidor (ADR-0014).
  - **Se retira el no-objetivo «compilar LaTeX en el servidor»:** el PDF existe y se rige por
    ADR-0014; esta spec ni lo repite ni lo restringe.
  - **Sigue en esta spec:** el paquete `.zip` reproducible con figuras y hash de versión (AC1,
    AC3), el `.docx` (AC2), CSL JSON, el catálogo de plantillas (AC6), la regla de borradores
    (AC4), el proyecto «Paper científico» (AC7) y el menú «Exportar».
  - **Un solo esquema de configuración:** el catálogo de plantillas (AC6) **amplía** el bloque
    `output:` de SPEC-044; no se crea otro.
  - **AC4 es lo urgente:** las descargas `paper.tex`, `paper.bib` y `paper.pdf` de SPEC-044
    hoy salen de cualquier artículo visible, sin marca de borrador. AC4 se extiende a ellas y
    T27.5 ya no depende de T27.1.
  - **T27.1 entregado (`GET /articles/{id}/paper.zip`):** el `.zip` se deriva de
    `output.formats: [latex]` (no se añade un valor `zip` al esquema), pasa por la misma regla
    de borradores que `paper.tex` y lleva `MANIFEST.json` con el hash de versión. Lo que el
    `.bib` contenga lo decide el Formateador (SPEC-044); filtrarlo a la biblioteca verificada
    es T27.2 (entregado): «biblioteca verificada» = las fuentes que `reference_existence` (SPEC-032) resolvió;
    el `.bib`, el CSL JSON (`GET /articles/{id}/paper.csl.json`, derivado de `latex`, sin valor nuevo en
    `output.formats`) y el `.zip` salen del mismo `LatexExport.references`. Una cita a una fuente no
    verificada queda sin entrada y el `.tex` la marca `[sin verificar]`.
  - **T27.3 entregado (`GET /articles/{id}/paper.docx`):** a diferencia del `.zip` y el CSL JSON, `docx`
    **sí** es un valor nuevo de `output.formats` (validado al cargar en `platform/projects/output.py`, mismo
    esquema): el `.docx` no se deriva de LaTeX ni necesita motor TeX, así que un proyecto puede ofrecerlo
    sin `latex`. Se genera a mano en OOXML con `zipfile` (**sin `python-docx`**: no se amplía la cadena de
    suministro de SPEC-020 y el resultado es determinista byte a byte). Pasa por la misma regla de borradores
    (`_export_mode`; banner y cabecera «BORRADOR», sufijo `-borrador`), reutiliza `LatexExport`
    (`all_refs`/`omitted`) para resolver citas con la regla de verificadas de T27.2 («[sin verificar]»), y el
    hash de versión es el de `latex_package.version_hash` (cabecera `X-Export-Version` y `docProps/custom.xml`).
    Límites: figuras fuera (`X-Docx-Figures-Omitted`), listas como texto, enlaces como texto con URL, sin TOC ni
    plantillas por revista.
  - **T27.4 entregado (catálogo de plantillas, AC6):** `output.template` ya no es un valor fijo: son válidos
    `generic` (incorporada; su salida y su `.zip` no cambian, hay ficheros dorados que lo comprueban) y los ids
    registrados en un bloque nuevo **dentro de `output:`** (`output.templates`, sin segundo esquema). Cada entrada:
    `id`, `name`, `formats` (subconjunto de `latex`/`pdf`; el `.docx` y el HTML no usan plantilla), `preamble`
    (`export/<fichero>.tex`), `files` opcional (`.sty`/`.cls` que viajan en el `.zip`, en orden alfabético), `license`
    y `source` (obligatorias si se incluye contenido) y `official_url`. Se valida **al cargar**
    (`platform/projects/output.py`): id inexistente/duplicado, ruta que escapa de `<proyecto>/export/`, fichero
    ausente, formato no soportado por la plantilla o plantilla que no cubre los formatos del proyecto son
    `TemplateError`. El contenido TeX pasa por `platform/projects/tex_safety.py` (lista cerrada: sin
    `\write`/`\immediate`/`\input`/`\include`/`\openin`/`\openout`/`\catcode`/`\csname`/`^^`, solo clases y
    paquetes de TeX Live de la imagen). **Licencias:** solo se incluyen plantillas propias y permisivas
    (`two-column`, Apache-2.0, en `paper-cientifico`); para las oficiales de congresos o revistas se enlaza con
    `official_url` (entrada solo-enlace: se lista en `/exports` pero no se puede elegir). `GET /exports` lista las
    plantillas (id, nombre, licencia) y `paper.tex`/`paper.zip`/`paper.pdf` aceptan `?template=<id>` validado contra
    el catálogo cargado (422 si no existe; el valor nunca forma una ruta). El selector en la UI es T27.7.
  - **T27.7 entregado (menú «Exportar» en el detalle del artículo):** sustituye a la tarjeta «Descargas» de SPEC-044
    (no se mantienen las dos). Vive en `projects/alejandria-magazine/components/ExportMenu.jsx` y su lógica pura
    (acciones según `/exports`, `?draft=true` en borrador, `?template=<id>` solo si no es la por defecto y solo en
    `.tex`/`.zip`/`.pdf`, avisos por cabecera y clasificación de errores) en `exportMenu.js`, con tests `node`. Una sola vía
    de descarga: `articlesApi.downloadExport(id, kind, params)`, ampliada con `zip`, `csl` y `docx`. El selector de plantilla
    se oculta si solo existe `generic`; las entradas solo-enlace son enlaces `https` no seleccionables; una plantilla que
    no admite un formato deshabilita esa acción. Tras descargar avisa (no bloquea) de las figuras omitidas del `.docx`
    (`X-Docx-Figures-Omitted`) y de las referencias no verificadas (`X-Export-Omitted-References`). **CORS:** el
    backend expone esas cabeceras y `Content-Disposition` con `expose_headers` (`_EXPOSED_HEADERS` en `app/main.py`), de modo
    que también funcionan con la API en otro origen. La comprobación en navegador está en `docs/qa/recorrido-paper.md` §9. El «selector de
    plantilla en el modal del Flow Designer» del §4 sigue sin cubrirse: esta tarea lo resuelve en el menú de exportación.
  - Queda pendiente decidir si el proyecto «Paper científico» (T27.6) se separa en su propia
    spec, porque no depende de la exportación. No afecta a esta enmienda.

## 1. Problema

- La salida es una **maquetación HTML imprimible** (`adapters/paper_layout.py`,
  `GET /articles/{id}/paper`) con una plantilla por estilo de cita. Una revista o un
  congreso piden LaTeX o .docx con su plantilla y un `.bib`; hoy el equipo tiene
  que rehacer el manuscrito a mano. *(Desde SPEC-044 hay `.tex` y `.bib` con una plantilla
  genérica y PDF opcional; falta el `.docx`, el paquete reproducible y las plantillas por
  revista.)*
- Las referencias existen solo dentro del texto formateado; no hay exportación
  CSL JSON. *(BibTeX lo emite SPEC-044 desde la bibliografía del Formateador, no desde la
  biblioteca verificada.)*
- El **Flow Designer abre vacío** («Diseña tu pipeline»): una persona
  investigadora no parte de un proyecto pensado para papers. AlejandrIA Magazine
  es una *revista*; no hay plantilla de proyecto «Paper científico» con su brief,
  guías de reporte y pasos propios (SPEC-013/T8.4 hace posible crearla sin tocar
  Python).

## 2. Objetivos / No-objetivos

- **Objetivos:** (a) exportar el manuscrito a **LaTeX** (sobre el exportador de SPEC-044) y
  **.docx** con plantillas por revista/congreso; (b) exportar **BibTeX/CSL JSON** de las
  referencias verificadas; (c) paquete descargable reproducible, **con las figuras** que el
  `.tex` referencia; (d) **plantilla de proyecto «Paper científico»** y flujo precargado en
  el Flow Designer; (e) que la regla de borradores (AC4) valga para **todas** las descargas,
  incluidas las de SPEC-044.
- **No-objetivos:** compilar a PDF (lo cubre SPEC-044 y su ADR-0014; esta spec no lo repite);
  plantillas de todas las revistas (se empieza por un conjunto pequeño extensible); enviar el
  manuscrito a plataformas de revistas; figuras generadas (queda fuera).

## 3. Criterios de aceptación (Given/When/Then)

- [ ] **AC1** — *Given* un artículo aprobado *When* se pide exportar a LaTeX
  *Then* se descarga un `.zip` con `main.tex`, la plantilla elegida, `references.bib` y las
  figuras que el `.tex` referencia (`figures/`). El `.bib` **solo contiene referencias de la
  biblioteca verificada**. El `.tex` lo genera el exportador de SPEC-044.
- [ ] **AC2** — *Given* el mismo artículo *When* se exporta a .docx *Then* conserva
  estructura IMRaD, citas y lista de referencias según el estilo elegido.
- [ ] **AC3** — *Given* una exportación *When* se repite con la misma versión
  *Then* el contenido es idéntico (determinista) y el paquete incluye el hash de la
  versión exportada.
- [ ] **AC4** — *Given* un artículo sin aprobación humana o con la compuerta
  bloqueante *When* se intenta exportar un paquete «final» (el `.zip`, el `.docx` **o las
  descargas `paper.tex`, `paper.bib` y `paper.pdf` de SPEC-044**) *Then* se rechaza; solo
  se permite un borrador marcado como tal, con marca de agua «borrador».
- [ ] **AC5** — *Given* contenido con caracteres especiales de LaTeX *When* se
  exporta *Then* se escapa correctamente y no es posible inyectar comandos
  (verificado con casos de prueba). *Cubierto para el exportador LaTeX por SPEC-044/T32.4;
  esta spec lo exige a todo exportador nuevo.*
- [ ] **AC6** — *Given* el catálogo de plantillas como dato del proyecto *When* se
  añade una plantilla nueva *Then* basta con registrarla en `template.yaml` y se
  valida al cargar, sin tocar Python. El catálogo **amplía** `output.template` de SPEC-044
  (que hoy solo admite `generic`): los valores válidos pasan a ser las plantillas
  registradas, sin crear un segundo esquema.
- [ ] **AC7** — *Given* un proyecto nuevo *When* se crea desde «Paper científico»
  *Then* trae agentes, brief, guías de reporte y un flujo precargado en el Flow
  Designer.

## 4. Diseño propuesto

- **Exportadores** en `backend/app/modules/agents/adapters/` (o módulo propio
  `platform/export/`), uno por formato, con interfaz común. El exportador LaTeX **ya existe**
  (`adapters/paper_latex.py`, SPEC-044/T32.4): los demás (`.docx`, CSL JSON, el `.zip`) se
  construyen sobre él o a su lado, sin duplicarlo.
- **Plantilla por proyecto (T27.6c, #713):** el motor ya no lee siempre la plantilla de AlejandrIA. Cada
  pieza —compuerta, bucle de revisión, abstención del Investigador, reglas del Flow Designer,
  fuentes de literatura, planificador/catálogo y la exportación (`output.formats` y catálogo de plantillas)—
  pide `alejandria.package(slug)`, con `slug` resuelto desde el `use_case_type` del proyecto del artículo
  (`platform/projects/resolution.py`; ejecución: `AgentState.project_slug`). Sin plantilla propia
  (`custom`, etc.) cae en AlejandrIA. Por eso `paper-cientifico` declara ahora `gate:`, `research:` y
  `planner:`. `seed_preloaded_flow` sigue siendo genérico: un proyecto `alejandria_magazine` creado por API
  recibe el flujo de su propia plantilla (efecto aceptado, cubierto por test).
- **Plantillas** versionadas en `backend/projects/<slug>/export/`, referenciadas
  desde `template.yaml` a través del bloque `output:` de SPEC-044 (`output.template`).
- **Escape y sandbox:** sin ejecución de código al exportar. La compilación a PDF es de
  SPEC-044 (`platform/latex_compile.py`, ADR-0014) y no se modifica aquí.
- **Regla de borradores (AC4):** una comprobación única, antes de generar cualquier descarga,
  que usan los exportadores de esta spec y los endpoints `paper.tex`, `paper.bib` y
  `paper.pdf` de SPEC-044.
- **Proyecto nuevo:** `backend/projects/paper-cientifico/template.yaml` con sus
  perfiles `.agent.md`, validado por `platform/projects/`.
- **Frontend:** menú «Exportar» en el detalle del artículo, que **unifica** la tarjeta
  «Descargas» de SPEC-044 (no se mantienen las dos), y selector de plantilla en el modal del
  Flow Designer.

## 5. Riesgos y mitigaciones

| Riesgo | Impacto | Mitigación |
|--------|---------|------------|
| Inyección de comandos LaTeX | Alto | Escape estricto y lista de entornos permitidos; tests dedicados |
| Licencias de plantillas de congreso | Medio | Incluir solo plantillas con licencia compatible; si no, enlazar a la oficial |
| Fidelidad .docx limitada | Medio | Documentar límites; empezar por estilos básicos |
| Exportar borradores como si fueran finales | Alto | Marca de agua «borrador» y AC4 |

## 6. Plan de pruebas

Pruebas de escape con corpus adversarial; prueba de determinismo; prueba del
contenido del `.bib` frente a la biblioteca; apertura del `.docx` en un lector
estándar; manual: crear proyecto desde la plantilla y recorrerlo.

## 7. Impacto operativo / observabilidad

Sin migración de datos. Métrica: exportaciones por formato. Los paquetes se generan
bajo demanda y no se almacenan (sin nueva retención). Flag
`MANUSCRIPT_EXPORT_ENABLED`.

## 8. Backlog (sincronización SDD)

```yaml
# sdd-sync v1
epic:
  id: E27
  title: "Exportación del manuscrito y plantilla Paper científico"
  area: area/backend
tasks:
  - id: T27.1
    title: "Paquete .zip reproducible (main.tex, plantilla, references.bib y figuras) con hash de versión, sobre el exportador LaTeX de SPEC-044"
    sev: high
    depends_on: [T32.4]
    acceptance: [AC1, AC3, AC5]
  - id: T27.2
    title: "Exportación CSL JSON y .bib desde la biblioteca verificada (el .bib de SPEC-044 sale de la bibliografía del Formateador)"
    sev: medium
    depends_on: [T32.4]
    acceptance: [AC1]
  - id: T27.3
    title: "Exportador .docx con estructura IMRaD y estilo de citas"
    sev: medium
    depends_on: []
    acceptance: [AC2, AC3]
  - id: T27.4
    title: "Catálogo de plantillas de revista/congreso que amplía output.template de SPEC-044, validado al cargar"
    sev: medium
    depends_on: [T27.1, T32.5]
    acceptance: [AC6]
  - id: T27.5
    title: "Regla: solo borradores sin aprobación y marca de agua, también en paper.tex, paper.bib y paper.pdf de SPEC-044"
    sev: high
    depends_on: [T32.7]
    acceptance: [AC4]
  - id: T27.6
    title: "Proyecto Paper científico con agentes, guías y flujo precargado en el Flow Designer"
    sev: medium
    depends_on: []
    acceptance: [AC7]
  - id: T27.7
    title: "Frontend: menú Exportar que unifica la tarjeta Descargas de SPEC-044, y selector de plantilla"
    sev: low
    depends_on: [T27.1, T27.3]
    acceptance: [AC1, AC2]
```
