# SPEC-044: Formateador sin pérdida de contenido y exportación del artículo a LaTeX/PDF

- **Estado:** Ready
- **Autor:** Equipo de plataforma (borrador asistido)
- **Fecha:** 2026-11-30
- **Épica:** E32 (GitHub Project)
- **ADR relacionado:** [ADR-0014](../adr/0014-motor-tex-compilacion-pdf.md) (motor TeX para el PDF, T32.6)
- **Severidad:** 🟠 (el Formateador puede perder contenido y el pipeline sigue) / 🟡 (exportación)

> **Estado de autoría:** Ready (2026-11-30). Aclarada el 2026-11-30 con `/speckit-clarify` (ver
> Clarifications): sin `[NEEDS CLARIFICATION]` abiertos; Q2 (motor TeX) cerrada el 2026-12-01
> con el ADR-0014.
> Se apoya en [SPEC-032](SPEC-032-publication-gate-framework.md) (compuerta de
> publicación y referencias deterministas), [SPEC-036](SPEC-036-scientific-review-by-criteria.md)
> (revisión) y [SPEC-043](SPEC-043-agent-planner.md) (la observación del 2026-11-26 que
> motivó la parte A salió de la misma prueba). No sustituye a ninguna.

> **Origen.** Dos observaciones:
> 1. En la prueba del 2026-11-26 un Formateador de 4B **eliminó la sección Discusión** y
>    el pipeline siguió; la compuerta lo detectó después. La persona usuaria ha vuelto a
>    verlo: el Formateador **elimina texto** (parte A).
> 2. Se pidió poder generar el artículo con un formato de salida tipo paper de revista
>    (documento LaTeX tipografiado, con título, resumen, índice, tablas, citas
>    numeradas y bibliografía), configurable (parte B).

## Clarifications

### Session 2026-11-30

- Q: En la primera entrega de la exportación (parte B), ¿basta con `.tex` y `.bib` editables o el
  PDF es imprescindible desde el principio? → A: Solo `.tex` y `.bib`. El PDF compilado queda para
  una **segunda entrega**; hasta entonces `pdf` no es un formato disponible en `output.formats`.
  Q2 (motor TeX) se difiere a esa segunda entrega, que es cuando hará falta el ADR.
- Q: Además de la plantilla genérica, ¿qué plantilla LaTeX concreta trae la primera entrega? →
  A: Solo la genérica (estilo arXiv). `generic` es la única plantilla válida en `output.template`
  hasta que se añadan otras; cualquier otro valor falla al cargar el proyecto.
- Q: Para un texto sin marcadores `[F#]`, ¿qué hace el Formateador con sus citas? → A: Respaldo con
  LLM verificado: el modelo reescribe las citas por trozos y su salida solo se acepta si conserva
  el texto (AC2); si no, se deja el original. Es lo implementado en la PR #694.
- Q: ¿Se entrega la parte A (corrección del Formateador) por separado y antes de la parte B? →
  A: Sí. La parte A (T32.1–T32.3, AC1–AC7) se entregó aparte en la PR #694, a petición del
  2026-11-30; la parte B (T32.4, T32.5, T32.7 y, después, T32.6) sigue en esta spec.

### Session 2026-12-01

- Q: Q2 — ¿Qué motor TeX compila el PDF y dónde se ejecuta? → A: **TeX Live instalado en la imagen
  Docker del backend, ejecutado como subproceso** (`pdflatex` + `bibtex`). Descartados: un contenedor
  aparte (servicio, API interna y despliegue desproporcionados para una descarga opcional) y
  `tectonic` (descarga paquetes de la red al compilar). Decisión de la persona mantenedora; razones,
  modelo de amenaza y consecuencias en [ADR-0014](../adr/0014-motor-tex-compilacion-pdf.md).
  El PDF sigue siendo opcional por proyecto (`output.formats`) y por despliegue: sin motor (local sin
  Docker) se desactiva con aviso. Se genera bajo demanda y no se almacena.
- Nota (2026-12-01, T27.5): las descargas `paper.tex`, `paper.bib` y `paper.pdf` quedan sujetas a
  **AC4 de [SPEC-039](SPEC-039-manuscript-export-and-paper-template.md)**: solo un artículo
  aprobado y publicado, con la compuerta sin bloqueantes vigente, se exporta como final; cualquier otro
  exige `?draft=true` (409 si no) y sale con marca de agua «BORRADOR».

## 1. Problema

### Parte A — el Formateador pierde contenido

- **La única guarda es de longitud, y deja perder hasta la mitad.** `run_formateador`
  envía el manuscrito entero al LLM y acepta su salida si mide al menos el 50 % del
  original (`formateador.py`, rama `len(result) >= len(cleaned_draft) * 0.5`). Un modelo
  pequeño puede omitir una sección completa, o resumir, y el resultado sigue pasando.
- **La ventana de contexto trunca en silencio.** La llamada fija `num_ctx=4096`. Un
  manuscrito que no cabe llega recortado al modelo, que «copia» solo lo que vio; el
  recorte se acepta como válido mientras supere la mitad.
- **El LLM hace un trabajo que es mecánico.** El Redactor ya cita con marcadores `[F#]`
  (instrucción de formato de cita en `redactor.py`) y existe `platform/citations`. Convertir
  esos marcadores al estilo elegido (APA, IEEE, Vancouver, Chicago, Nature, ACL) no
  requiere un modelo, y las referencias ya se construyen sin LLM
  (`format_source_deterministic`). El único uso del LLM es justo el que puede dañar el texto.
- **`clean_references_section` corta hacia abajo.** Quita desde la **última** cabecera de
  referencias hasta el final del texto. Si tras esa cabecera hay otra sección (por ejemplo
  un apéndice), también se pierde.

### Parte B — no hay salida LaTeX

- El Publicador genera una maquetación HTML imprimible (`paper_html`, en
  `paper_layout.py`, con una plantilla por estilo de cita) y nada más. No hay `.tex`, `.bib`
  ni PDF, y no existe un motor TeX en el repositorio.
- Pasar de Markdown a LaTeX es una transformación mecánica y, hecha con un LLM, repetiría
  el fallo de la parte A.

## 2. Objetivos / No-objetivos

- **Objetivos:**
  (a) el Formateador **nunca elimina ni altera texto ni contenido**: solo cambia las
  marcas de cita y añade la bibliografía; esto se **verifica** en cada ejecución, no se
  confía en el modelo;
  (b) la conversión de citas es **determinista** siempre que el texto lleve marcadores
  `[F#]`; el LLM, si se conserva como respaldo, no puede reducir el texto;
  (c) un renderizador **determinista y sin LLM** que emita `.tex` y `.bib` del artículo
  publicado, con una plantilla configurable;
  (d) compilación opcional a PDF, en sandbox y sin red (segunda entrega, T32.6; ADR-0014);
  (e) la configuración de salida se declara en `template.yaml` y se valida al cargar el
  proyecto, como el resto de la plantilla.
- **No-objetivos:**
  - Plantillas de revista concretas (Elsevier, Springer, IEEEtran con sus clases): la
    primera entrega es una plantilla genérica; añadir más es trabajo posterior.
  - Generar **figuras** (diagramas ilustrados, imágenes): quedan fuera. Una imagen ya
    almacenada puede incluirse; no se descarga ninguna desde la red.
  - Cambiar la compuerta de publicación, la revisión o el flujo del pipeline.
  - Editar el LaTeX desde la interfaz.

## 3. Criterios de aceptación (Given/When/Then)

### Parte A — Formateador sin pérdida

- [ ] **AC1** — *Given* un borrador con N secciones y párrafos *When* corre el Formateador
  *Then* el cuerpo resultante, tras retirar las marcas de cita y la bibliografía, **coincide
  con el borrador** salvo espacios en blanco: mismas cabeceras y mismos párrafos, en el
  mismo orden. Un test lo comprueba con un borrador de varias secciones.
- [ ] **AC2** — *Given* una salida del LLM que omite, acorta o altera cualquier párrafo o
  cabecera (aunque mida más del 50 % del original) *When* el Formateador la valida *Then*
  **la descarta**, conserva el cuerpo original con las citas convertidas por el camino
  determinista, y deja un aviso en el log del pipeline y en la traza de explicabilidad. La
  regla de longitud del 50 % deja de ser el criterio de aceptación. El modelo solo interviene
  para un texto sin marcadores `[F#]`, por trozos que caben en su ventana y siempre tras este
  verificador.
- [ ] **AC3** — *Given* un borrador con marcadores `[F#]` *When* se aplica un estilo
  (`apa`, `ieee`, `vancouver`, `chicago`, `nature`, `acl`) *Then* las citas se convierten
  **sin llamar al LLM**, resolviendo cada `[F#]` contra las fuentes del estado, y el
  número o el autor-año de cada cita coincide con su entrada de la bibliografía. Un test
  comprueba que no se invoca `call_llm`.
- [ ] **AC4** — *Given* un marcador `[F#]` que no corresponde a ninguna fuente citable
  *When* se convierte *Then* no se inventa una referencia: el marcador se conserva o se
  señala como aviso, y la compuerta de publicación (SPEC-032) lo trata como ya lo hace con
  una cita sin respaldo.
- [ ] **AC5** — *Given* un manuscrito mayor que la ventana de contexto del modelo *When*
  se procesa *Then* **nunca se envía recortado**: se procesa por secciones, o se usa solo
  el camino determinista; un test con un borrador más largo que `num_ctx` comprueba que no
  se pierde ninguna sección.
- [ ] **AC6** — *Given* un borrador cuya cabecera «Referencias» va seguida de otra sección
  (por ejemplo un apéndice) *When* se limpia la bibliografía anterior *Then* solo se
  elimina la lista de referencias y **se conserva la sección posterior**.
- [ ] **AC7** — *Given* cualquier ejecución del Formateador *When* termina *Then* la traza
  indica qué camino se usó (determinista o LLM), cuántas secciones y párrafos tenía el
  original y cuántos conserva el resultado, y si se descartó una salida del modelo.

### Parte B — exportación a LaTeX/PDF

- [ ] **AC8** — *Given* un artículo publicado y un proyecto con `output.formats` que incluye
  `latex` *When* se pide la exportación *Then* se obtienen un `.tex` y un `.bib` generados
  **sin LLM** (un test comprueba que no se llama a `call_llm`) y descargables por la API.
  La descarga como «final» está sujeta a AC4 de SPEC-039 (T27.5): un artículo no aprobado, o con la
  compuerta bloqueante, solo se descarga como borrador marcado (`?draft=true`).
- [ ] **AC9** — *Given* el texto formateado de un artículo *When* se renderiza a LaTeX
  *Then* **todas las cabeceras y todos los párrafos** del texto aparecen en el `.tex`, en
  orden; un test compara el contenido tras retirar los comandos LaTeX.
- [ ] **AC10** — *Given* texto con caracteres especiales de LaTeX (`& % $ # _ { } ~ ^ \`)
  o con intentos de inyección (`\write18`, `\input`, `\immediate`) *When* se renderiza
  *Then* se escapan o se rechazan y el contenido del artículo **no puede ejecutar comandos
  ni leer ficheros** al compilarse; un test lo comprueba con cadenas hostiles.
- [ ] **AC11** — *Given* las referencias de un artículo *When* se emite el `.bib` *Then*
  hay una entrada por cada referencia que la bibliografía determinista imprime, las claves
  coinciden con las citas del `.tex`, y una fuente incompleta no se emite (misma regla que
  SPEC-032 AC2).
- [ ] **AC12** — *Given* un bloque `output:` en `template.yaml` *When* se carga el proyecto
  *Then* se valida (formatos y plantilla conocidos) y un valor desconocido **falla al
  cargar**, no al exportar. `pdf` es un formato válido desde T32.6; si el despliegue no tiene motor TeX, se
  desactiva con aviso al exportar, no al cargar.
- [ ] **AC13** — *Given* `output.formats` con `pdf` y un motor TeX disponible *When* se
  compila *Then* corre en un sandbox **sin `shell-escape`, sin red y con límite de
  tiempo**; si falla o excede el límite, el `.tex` sigue disponible, el fallo se informa
  con su motivo y **no se marca el PDF como generado**. Sin motor TeX en el despliegue, `pdf`
  se desactiva con aviso y el resto de la exportación no cambia (T32.6, ADR-0014).
- [ ] **AC14** — *Given* tablas Markdown en el texto *When* se renderiza *Then* salen como
  tablas LaTeX con el mismo contenido de celdas; una imagen solo se incluye si ya está
  almacenada y **nunca se descarga ninguna desde la red**.
- [ ] **AC15** — *Given* un artículo publicado *When* la persona abre su ficha *Then* ve las
  descargas disponibles según el proyecto (`.tex`, `.bib` y, con motor TeX, `.pdf`), con las cadenas por
  i18n (es/en), y los dos builds de Vite pasan. Si el artículo solo es exportable como borrador
  (AC4 de SPEC-039, T27.5), los botones lo dicen y la ficha explica por qué.

## 4. Diseño propuesto

### Parte A

- **Camino determinista primero.** Un módulo de conversión de citas (junto a
  `platform/citations`) resuelve cada `[F#]` contra las fuentes del estado y lo reescribe
  al estilo elegido. Es el camino por defecto y el que asegura AC3.
- **El LLM no reescribe el manuscrito.** Si se conserva el paso con modelo (para texto con
  citas que no llevan `[F#]`), su salida pasa por un **verificador estructural**: se extraen
  las cabeceras y los párrafos del original y de la salida, se normalizan las marcas de
  cita y los espacios, y deben coincidir uno a uno. Cualquier diferencia descarta la salida
  (AC2). Esto sustituye al umbral del 50 %.
- **Sin truncado.** Se procesa por secciones o solo de forma determinista; nunca se envía
  más que la ventana (AC5).
- **`clean_references_section`** recorta solo el bloque de referencias, hasta la siguiente
  cabecera de igual o mayor nivel (AC6).
- **Traza.** El camino usado, los conteos y el descarte se anotan por los mecanismos de
  explicabilidad existentes (T9.1), sin tocar `group_executions`.

### Parte B

- **Un renderizador hermano de `paper_layout.py`.** `markdown_to_latex` comparte el análisis
  de Markdown con `markdown_to_html` y emite `.tex`; `references_to_bibtex` emite `.bib`
  desde las mismas fuentes que `format_source_deterministic`. Ninguno llama al LLM.
- **Capacidad.** Se añade como un renderizador más de la capacidad `format` que usa el
  Publicador; el Publicador no cambia de forma, solo declara qué formatos produce según el
  proyecto.
- **Configuración** en `template.yaml`, validada al cargar:
  ```yaml
  output:
    formats: [html, latex]      # html | latex | pdf | docx (docx: SPEC-039/T27.3)
    template: generic           # plantilla LaTeX: `generic` o un id de `output.templates` (SPEC-039/T27.4)
  ```
- **Plantilla `generic`:** título, autores y afiliaciones, resumen, índice, secciones
  numeradas, tablas y bibliografía con `natbib` o `biblatex`. Más plantillas, después.
- **Escapado y seguridad (AC10):** todo texto de usuario o de modelo se escapa; la
  plantilla fija los paquetes permitidos; nada de `\input`, `\include` ni `\write18` sale del
  contenido.
- **PDF (AC13):** opcional. Un subproceso con TeX Live de la imagen del backend (ADR-0014),
  `-no-shell-escape`, ficheros paranoicos, entorno limpio, sin red (supuesto, no garantía) y con
  tiempo máximo; módulo `platform/latex_compile.py`. Si el motor no está instalado, la opción `pdf` se desactiva con
  aviso, no rompe la exportación.
- **API:** `GET /articles/{id}/paper.tex`, `.bib` y `.pdf`, con el mismo control de acceso
  que `GET /articles/{id}/paper`. Se generan **bajo demanda y no se almacenan**, así que no
  hay tabla nueva ni ventana de retención.
- **Frontend:** `projects/<slug>/` (la ficha del artículo): botones de descarga según los
  formatos del proyecto. Las cadenas, por i18n es/en.

## 5. Riesgos y mitigaciones

| Riesgo | Impacto | Mitigación |
|--------|---------|------------|
| Se sigue perdiendo texto por un camino no cubierto | Se publica un artículo incompleto | Verificador estructural en cada ejecución (AC1, AC2) y traza con conteos (AC7). |
| Texto sin marcadores `[F#]` | La conversión determinista no aplica | Conservar el respaldo con LLM, pero siempre tras el verificador; si falla, se conserva el original. |
| LaTeX con contenido hostil | Lectura de ficheros o ejecución al compilar | Escapado total, sin `shell-escape`, sin red, tiempo máximo y sandbox (AC10, AC13). |
| El motor TeX engorda la imagen y amplía la superficie | Coste operativo y de seguridad | PDF opcional y desactivable; ADR-0014 (§9 Q2) con el modelo de amenaza; cerca de 300 MB más en la imagen. |
| Se espera una plantilla de revista concreta | Expectativa incumplida | Dejarlo explícito en No-objetivos; la plantilla genérica es el primer paso. |
| La exportación diverge del HTML publicado | Dos versiones del mismo artículo | Ambos parten del mismo texto formateado y del mismo análisis de Markdown. |

## 6. Plan de pruebas

- **Parte A:** borrador de varias secciones sin pérdida (AC1); salida del LLM simulada que
  omite una sección, o que mide el 60 %, se descarta (AC2); la conversión de `[F#]` no
  invoca `call_llm` y cada cita casa con su referencia (AC3, AC4); borrador mayor que
  `num_ctx` (AC5); apéndice tras «Referencias» (AC6); la traza trae conteos (AC7).
- **Parte B:** `.tex` y `.bib` sin LLM (AC8); contenido íntegro (AC9); cadenas hostiles
  (AC10); coherencia `.bib`/`.tex` y fuente incompleta (AC11); carga de `template.yaml`
  con valores válidos e inválidos (AC12); compilación con límite de tiempo y fallo (AC13);
  tablas y una imagen no almacenada (AC14); `npm run build`, `npm run build:public`,
  `check_i18n.py` (AC15).
- **EDD:** un caso en el dataset del Formateador que pierda una sección y falle a propósito,
  con su `provenance` declarada.
- **Manual:** reproducir la prueba del 2026-11-26 con el modelo pequeño que borró la
  Discusión y comprobar que ahora el texto sale íntegro; compilar el `.tex` de un artículo
  real con el motor TeX elegido.

## 7. Impacto operativo / observabilidad

- Sin migraciones ni tablas nuevas: los ficheros se generan bajo demanda.
- Métricas: salidas del LLM descartadas por el verificador, ejecuciones por camino
  determinista, exportaciones por formato, compilaciones fallidas o agotadas.
- Compatibilidad: sin `output:` en la plantilla se mantiene el HTML actual. *Rollback:*
  quitar `latex` y `pdf` de `output.formats`.
- La parte A es una corrección y puede publicarse sin esperar a la parte B.

## 8. Backlog (sincronización SDD)

```yaml
# sdd-sync v1
epic:
  id: E32
  title: Formateador sin pérdida de contenido y exportación a LaTeX/PDF
  area: area/backend
tasks:
  - id: T32.1
    title: "Verificador estructural del Formateador: descartar salidas del LLM que pierdan cabeceras o párrafos; sin truncado por ventana"
    sev: high
    depends_on: []
    acceptance: [AC1, AC2, AC5, AC7]
  - id: T32.2
    title: "Conversión determinista de citas [F#] al estilo elegido, sin LLM"
    sev: high
    depends_on: [T32.1]
    acceptance: [AC3, AC4]
  - id: T32.3
    title: "clean_references_section solo recorta la lista de referencias y conserva lo posterior"
    sev: high
    depends_on: []
    acceptance: [AC6]
  - id: T32.4
    title: "Renderizador determinista a LaTeX y BibTeX, con escapado y plantilla generic"
    sev: medium
    depends_on: [T32.1]
    acceptance: [AC8, AC9, AC10, AC11, AC14]
  - id: T32.5
    title: "Bloque output: en template.yaml validado al cargar el proyecto"
    sev: medium
    depends_on: []
    acceptance: [AC12]
  - id: T32.6
    title: "Compilación opcional a PDF en sandbox, sin shell-escape ni red, con límite de tiempo (requiere ADR del motor TeX)"
    sev: medium
    depends_on: [T32.4]
    acceptance: [AC13]
  - id: T32.7
    title: "Descargas .tex/.bib en la ficha del artículo (es/en) y endpoints de exportación"
    sev: low
    depends_on: [T32.4, T32.5]
    acceptance: [AC8, AC15]
```

## 9. Preguntas abiertas

- **Q1 — Alcance de la entrega.** *Cerrada* (2026-11-30): la parte A se entrega por separado y
  antes (PR #694).
- **Q2 — Motor TeX.** *Cerrada* (2026-12-01): TeX Live en la imagen del backend, como
  subproceso (ver Clarifications y ADR-0014).
- **Q3 — Plantillas.** *Cerrada* (2026-11-30): solo la genérica en la primera entrega.
- **Q4 — PDF en la primera entrega.** *Cerrada* (2026-11-30): solo `.tex` y `.bib`; el PDF, en
  una segunda entrega.
- **Q5 — Texto sin marcadores.** *Cerrada* (2026-11-30): se conserva el respaldo con LLM,
  siempre tras el verificador.

Ninguna pregunta abierta.
