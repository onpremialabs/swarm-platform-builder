# Tarea #782 — En estilos numéricos, las citas del .tex/PDF apuntaban a la fuente equivocada

- **Fecha:** 2026-12-10
- **Issue:** [#782](https://github.com/onpremialabs/swarm-platform-builder/issues/782) (encontrado en la verificación de #708)
- **Rama:** `fix/782-numeracion-citas-latex` → `develop`
- **PR:** [#783](https://github.com/onpremialabs/swarm-platform-builder/pull/783)

## Qué se hizo

En `ieee`, `vancouver` y `nature`, la bibliografía compilada usa ahora el mismo número que
el texto: las entradas salen en orden de número y una fuente sin verificar deja su hueco.

## Por qué

El texto conserva literal el número que asignó el Formateador, pero `unsrtnat` numeraba la
bibliografía por orden de primera aparición y solo con las fuentes verificadas. Con el texto
«Gamma [3] … Alfa [1] … Beta [2]», la bibliografía salía [1] Gamma, [2] Alfa, [3] Beta.

## Dónde

- `backend/app/modules/agents/adapters/paper_latex.py`:
  - `_pin_reference_numbers`: en el preámbulo, fija el contador `NAT@ctr` de `natbib` antes
    de cada entrada con el número de su clave `ref<n>`.
  - `build_latex_export`: solo en estilos numéricos, añade eso y un `\nocite` inicial para
    listar las entradas en orden.
- `backend/tests/test_latex_numeric_citations.py` (nuevo).
- `backend/tests/golden/generic_ieee_{final,draft}.tex`: actualizados con esas líneas. Los
  de APA no cambian.

Se descartó renumerar las citas del texto: SPEC-044/AC11 exige conservarlas literales, y el
HTML y el `.docx` usan los mismos números.

## Verificación

- Pruebas nuevas: compilan con `pdflatex`/`bibtex` los tres estilos y la plantilla a dos
  columnas, con las citas desordenadas y una fuente sin verificar, y leen el PDF. Sin el
  arreglo fallan 7 de 10.
- En la CI las pruebas que compilan se saltan si no hay TeX; las de texto sí corren.
- La prueba de contenido hostil (SPEC-044/AC10) obligó a poner la definición en el
  preámbulo y no en el cuerpo; no se modificó.

- Suite completa en Windows: 2893 pasan, 39 saltadas, 2 fallan y ya fallaban antes
  (`test_la_logica_del_aviso_de_autoaprobacion_con_node`,
  `test_a_fresh_dev_database_is_created_and_migrated`).

## Pendiente (no incluido)

- Con estilo IEEE y artículo en español, la sección de fuentes sin verificar sale titulada
  en inglés.
- El resto de #708 (imagen Docker y aislamiento de la compilación).
