# Tarea #803 — Los textos que pone la plataforma siguen el idioma del artículo

- **Fecha:** 2026-12-10
- **Issue:** [#803](https://github.com/onpremialabs/swarm-platform-builder/issues/803)
- **Rama:** `fix/803-textos-segun-idioma` → `develop`
- **PR:** https://github.com/onpremialabs/swarm-platform-builder/pull/804

## Qué pasaba

Con el Redactor en inglés y formato APA, la bibliografía se titulaba «Referencias» y la compuerta
marcaba `imrad_structure` como fallido. La marca de agua decía «BORRADOR».

## Por qué

El Formateador y la sección de referencias sin verificar elegían el idioma según el **estilo de
cita** (APA y Vancouver → español). La marca de agua, la marca «sin verificar» y los rótulos del
`.docx` eran fijos.

## Qué se hizo

Todos esos rótulos siguen el `output_language` del Redactor: español si es `es`, inglés en
cualquier otro caso.

- `adapters/paper_latex.py`: `labels(language)`; marca de agua, bibliografía, referencias sin
  verificar y `[unverified]`.
- `adapters/formateador.py`: título de la bibliografía.
- `adapters/docx_export.py`: banner y cabecera de borrador, «Abstract», marcas y `w:lang`.
- `routers/agents.py`: el idioma del Redactor llega a la ejecución aunque el Redactor no esté en
  el flujo.

**Cambio de comportamiento:** un artículo en español con IEEE pasa a titular «Referencias» (antes
«References»). Cinco pruebas daban por hecho la regla antigua y ahora declaran el idioma.

## Verificación

- `tests/test_labels_follow_language.py` (nuevo).
- Suite completa del backend: 2964 pasan, 39 se saltan, 2 fallan. Los dos fallos son conocidos en
  Windows y no tocan este cambio.
- Ejecución real del flujo en inglés con Ollama: sección «References», marca de agua «DRAFT»,
  compuerta superada y PDF compilado.

## Pendiente (no incluido)

- No se abrió el `.docx` en Word; solo lo cubren las pruebas.
- La ruta del Formateador ejecutado sin el Redactor no tiene prueba propia.
- Siguen en español los nombres de fichero (`-borrador`), los comentarios dentro del `.tex` y
  `.bib`, la nota del CSL JSON y la etiqueta «documento aportado por el autor» de la bibliografía.
