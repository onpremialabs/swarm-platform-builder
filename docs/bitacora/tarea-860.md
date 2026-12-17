# Tarea #860 — T34.9: criterio de compuerta para cifras sin origen en propuesta y descripción de sistema

## 2026-12-17 07:40 — Completada (AC17)

- **Rama:** `feat/860-cifras-sin-origen-tipos`
- **PR:** contra `develop`, con `Closes #860` (relacionada con #841, que no se cierra)
- **Spec/ADR:** SPEC-046 (AC17, §4 «Cifras sin origen»); ADR-0011 (lo que no se comprueba no se aprueba); épica #851
- **Dependencias:** #854 y #857 (cerradas y mergeadas)

### Qué se hizo y por qué
Un manuscrito `design_proposal` o `system_description` puede traer cifras que el modelo inventó. La
compuerta ahora bloquea cada cifra del cuerpo que no esté en la propuesta del autor, el título, la
descripción de la ejecución, la lista de componentes, las tablas confirmadas o el fragmento de la
cita que acompaña a su frase, y lista cada una con su frase y su línea. Sin LLM.

- `platform/figures.py` (nuevo): extractor y normalizador de cifras, compartido con SPEC-033/T21.6
  (la regla de IMRaD la escribirá esa tarea; aquí se comparte solo el extractor). Aplica las
  exclusiones de AC17 (referencias, DOI, URL, metadatos del encabezado, versiones, nombres con
  número, años de cita, numeración, enteros 0–12 sin unidad ni «%») y normaliza separadores
  decimal y de miles sin admitir redondeo; «%» forma parte de la cifra.
- `publication_gate/unsourced_figures.py` (nuevo): el criterio `unsourced_figures`, los orígenes
  del artículo y `register_origin_provider`, el punto de extensión para las tablas del autor
  (T34.8/#859), que no se necesitan para que esto funcione.
- `paper_types.py` + `template.yaml`: clave `unsourced_figures: true` por tipo (los dos tipos
  nuevos). La compuerta no nombra tipos; un tipo que no lo declara, o ninguno, no cambia (AC3).
  Responsable del criterio en `gate.responsible`: `redactor`.
- `gate.py`, `service.py`, `explain.py`: el criterio corre tras la estructura; el servicio reúne los
  orígenes y el mapa de citas; el informe guarda `figure_origins_sha256` y `is_current` lo compara,
  de modo que cambiar la propuesta, la descripción o los componentes obliga a reevaluar. Sin
  orígenes el criterio queda `not_verified`. Bloquea con el mismo modo `gate_enforce` que el resto.
- Frontend: etiqueta del criterio, líneas de evidencia (cifra, línea y frase) y resumen en el panel
  de la compuerta (`gate.js`, catálogos es/en).
- `docs/specs/SPEC-046` §4 (decisiones) y `docs/governance/data-retention.md` (la evidencia cita la
  frase del manuscrito; la huella de orígenes).
- Sin cambio de esquema: no hay migración (la última sigue siendo 0024).

### Definition of Done
- [x] AC17 — tests unitarios en `tests/test_unsourced_figures.py`: cifra con origen y sin origen,
  cada origen (propuesta, título, descripción, componentes, fragmento de cita que acompaña y no
  acompaña, proveedor registrado), cada exclusión (versiones, nombres con número, años de cita,
  numeración, rótulos, 0–12, URL/DOI/arXiv/correo, referencias y metadatos) y cada normalización
  (decimal, miles, ambiguo «1.234», sin redondeo, «%»); integración en la compuerta, en el servicio
  (informe guardado, reevaluación al cambiar la propuesta) y en el panel (estructural). AC3: sin tipo
  el informe no trae el criterio ni la huella.

### Verificación
- `tests/test_unsourced_figures.py` → 47 pasan.
- Dirigidos y estructurales (`test_paper_type_behaviour`, `test_project_paper_types`,
  `test_paper_types_catalog`, `test_gate_explain`, `test_gate_report_api`, `test_publication_gate`,
  `test_gate_placeholders`, `test_gate_citation_support`, `test_author_proposal`, `test_i18n_checks`,
  `test_data_retention` y los de arriba) → 314 pasan y 1 falla (`test_frontend_gate` con node, uno de
  los 7 conocidos de `tarea-853.md`: su regex no admite saltos de línea CRLF).
- Suite completa (`python -X utf8 -m pytest -q -p no:warnings`, backend/, Windows, 26 min) → 3509
  pasan, 39 saltados, 2 fallos conocidos de `tarea-853.md`: `test_frontend_gate`
  (`test_la_logica_del_aviso_de_autoaprobacion_con_node`) y `test_no_tracked_databases`. Los otros 5
  conocidos pasaron en esta ejecución.
- `scripts/validate_specs.py`, `scripts/check_i18n.py`, `check_design_tokens.py`, `check_contrast.py`
  y `check_async_states.py` → OK. `npm ci`, `npm run build` y `npm run build:public` → compilan.
- `python -X utf8 -m evals.agent_behavior.gate` → ninguna métrica bajo su umbral (replay: no evalúa
  al modelo).
- Probado a mano con un manuscrito de ejemplo: detecta «99%» y «2024» sin origen y deja pasar
  versión, SHA-256, año de cita, «Tabla 2», «[12]», DOI, URL y «3 modos».
- **No se probó el panel en un navegador**, solo que compila y los textos existen en es/en.

### Límites del detector
- Falsos positivos: un año fuera de una cita («en 2024»); un número de código o de una tabla de
  configuración («puerto 8080»); cifras en palabras («tres») no se miran (falso negativo);
  un nombre con número con espacio («Llama 3.1», «Windows 11» >12) cuenta como cifra; un número de
  fecha («15 de enero de 2026» → 2026); un separador de miles con espacio («10 000») se lee como dos
  cifras; una cifra reescrita («cuarenta y cinco por ciento», «un tercio») no se reconoce.
- Falsos negativos: una cifra que coincide por casualidad con otra del origen (el origen es una
  bolsa de números: no comprueba que signifique lo mismo); «1.234» se acepta si el origen dice
  «1234» o «1.234» por ser ambiguo; un número dentro de un nombre propio con letras pegadas queda
  fuera; el fragmento de cita se asocia por la frase guardada (recortada), y una frase muy
  reescrita por el Formateador puede dejar de coincidir (entonces bloquea: falla cerrada).
- No se examina el código: un bloque de código con números se trata como texto.
- Un informe anterior a esta tarea no trae la huella de orígenes: sigue vigente hasta reevaluar.

### Fuera de alcance / notas
- Las tablas del autor (#859/T34.8) serán origen cuando existan, vía `register_origin_provider`;
  hoy no hay proveedor registrado. `clear_confirmations` sigue siendo donde se anularán.
- #841 (cifras de la propuesta trazables a ella) queda cubierta en cuanto a la compuerta; el issue no
  se cierra aquí.
