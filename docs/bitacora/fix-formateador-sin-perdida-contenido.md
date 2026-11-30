# Formateador sin pérdida de contenido (SPEC-044, parte A)

## 2026-11-30 — Completada ✅

- **Rama:** `fix/formateador-sin-perdida-contenido`
- **PR:** la de esta rama → `develop` (sin issue: petición directa de la persona usuaria, que vio
  al Formateador eliminar texto)
- **Spec/ADR:** [SPEC-044](../specs/SPEC-044-latex-export-lossless-formatter.md) (PR #693, aún
  Draft). Cubre T32.1, T32.2 y T32.3 y los AC1–AC7. La parte B (LaTeX/PDF) **no** está en esta PR.
- **Dependencias:** ninguna.

### Dónde estaba el problema
`backend/app/modules/agents/adapters/formateador.py`, en `run_formateador`:

1. **Guarda de longitud insuficiente.** Se mandaba el manuscrito entero al LLM y se aceptaba su
   salida si medía al menos el 50 % del original. Un modelo pequeño podía omitir media sección y
   pasar (la prueba del 2026-11-26 perdió la sección Discusión).
2. **Truncado por ventana.** La llamada fija `num_ctx=4096`; un manuscrito mayor llegaba recortado
   y el modelo «copiaba» solo lo que veía.
3. **`clean_references_section`** cortaba desde la última cabecera «Referencias» **hasta el final
   del texto**, así que un apéndice posterior se perdía.
4. El LLM hacía un trabajo mecánico: el Redactor ya cita con `[F#]` y las referencias ya se
   construían en código. Era el único paso con riesgo de dañar el texto.

### Qué se hizo y por qué
- **`platform/manuscript.py` (nuevo):** `is_lossless` compara el texto antes y después **bloque a
  bloque** (párrafos y cabeceras, en orden) tras retirar las marcas de cita; cualquier palabra
  cambiada, bloque omitido, añadido o reordenado lo rechaza, mida lo que mida la salida.
  `split_references_section` separa el cuerpo del bloque de referencias y conserva lo posterior.
  `split_chunks` trocea por secciones sin perder ni un carácter y marca como no enviable un párrafo
  mayor que el límite. `structure_counts` da los recuentos para la traza.
- **`platform/citation_style.py` (nuevo):** `convert_citation_markers` reescribe cada `[F#]` al
  estilo elegido **sin LLM**, resolviendo el marcador por `doc_id` contra la bibliografía, de modo
  que el número (IEEE, Vancouver, Nature) o el autor-año (APA, Chicago, ACL) del texto coincide con
  el de la lista. Lo que no se puede resolver —marcador desconocido, fuente fuera de la
  bibliografía, autor que no se sabe leer— **se deja tal cual y se avisa**: no se inventa nada.
- **`formateador.py`:** si hay marcadores `[F#]`, camino determinista (el LLM no se llama). Si no
  los hay, respaldo con LLM **por trozos que caben en la ventana** (`_MAX_CHARS_PER_CALL = 4000`),
  cada uno aceptado solo si `is_lossless`; un trozo omitido, alterado, demasiado largo o que falla
  se conserva como estaba. Una red de seguridad final repite la comprobación sobre el cuerpo
  completo y, si falla, publica el original. La bibliografía se coloca **entre el cuerpo y lo que
  hubiera tras las referencias**.
- **`platform/citations.py`:** `MARKER_RE` y `CITE_ID_RE` pasan a ser públicos (el contrato del
  marcador `[F#]`), para no importar nombres privados.
- **`domain/entities.py`:** `formatter_report` en `AgentState` (AC7): camino usado, cabeceras y
  párrafos antes y después, citas convertidas o sin resolver, trozos del modelo aceptados,
  descartados o dejados por largos.
- **`README.md`:** retirada la descripción de la regla del 50 %.

### Definition of Done (SPEC-044 parte A)
- [x] **AC1** — el cuerpo sale idéntico salvo marcas de cita, en los 6 estilos
  (`test_el_texto_sale_integro_en_cada_estilo_y_sin_llamar_al_llm`).
- [x] **AC2** — una salida del modelo que omite una sección se descarta aunque mida más del 50 %
  (`test_una_salida_del_llm_que_omite_una_seccion_se_descarta_aunque_mida_mas_del_50`); la regla de
  longitud ya no es el criterio.
- [x] **AC3** — conversión sin llamar al LLM, con el número del texto igual al de la bibliografía.
- [x] **AC4** — un marcador sin fuente se conserva y se avisa; no se inventa una referencia.
- [x] **AC5** — un manuscrito mayor que la ventana se procesa por trozos que caben y un párrafo
  gigante se deja íntegro (`test_un_manuscrito_mayor_que_la_ventana_no_se_envia_recortado`).
- [x] **AC6** — el apéndice tras «Referencias» se conserva.
- [x] **AC7** — `formatter_report` en el resultado, con los recuentos.

### Verificación
- `python -m pytest -q tests/test_formateador_sin_perdida.py` (desde `backend/`, con
  `DEBUG=true SECRET_KEY=ci-secret-not-for-prod`): 49 passed.
- Tests existentes que tocan el Formateador (`test_citation_map_wiring`, `test_agent_temperature`,
  `test_engine_capability_parity`, `test_edd_*`, `test_flow_rules`, `test_abstention_state`,
  `test_redactor_citations`, `test_gate_citation_support`, `test_paper_acl_format_reachable`):
  229 passed. En `test_citation_map_wiring`, el escenario «formateador_reescribe» sigue válido: el
  texto final difiere del borrador (por la conversión determinista) y el mapa de citas se guarda
  sobre su huella.
- Suite completa (`python -m pytest -q`, 11 min): 2304 passed, 38 skipped, 1 failed, 7 errors. El
  fallo es `test_no_tracked_databases::test_a_fresh_dev_database_is_created_and_migrated` (WinError 32
  al borrar un `dev.db` temporal en Windows) y los 7 errores son de `test_language_selector` y
  `test_traceability_abstention`, que necesitan `frontend/node_modules` y este worktree no lo tiene.
  Son los mismos que en las PRs #684-#692 y ninguno toca el Formateador.

### Límites y decisiones
- **El orden de la bibliografía no cambia** (orden de las fuentes, no de primera aparición). Los
  números del texto se ajustan a él. Un orden por primera cita sería otro cambio.
- **Autores ambiguos.** Una cadena como «Smith, Lee» o «Smith, John, Lee, Kate» no se sabe si lista
  apellidos o nombres: en estilos autor-año el marcador se deja y se avisa, en vez de adivinar.
- **Texto sin marcadores `[F#]`** conserva el respaldo con modelo, pero verificado (es la propuesta
  de la pregunta abierta Q5 de SPEC-044; si se decide otra cosa se retira ese camino).
- **Sin cambios de esquema ni de retención:** no hay tablas nuevas.
- **No hecho:** el caso EDD del Formateador que pierde una sección (plan de pruebas de SPEC-044) y
  toda la parte B (LaTeX/PDF).
