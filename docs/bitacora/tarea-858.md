# Tarea #858 — T34.7: proponer la lista de componentes desde la propuesta del autor y confirmarla

## 2026-12-17 07:50 — Completada (AC14)

- **Rama:** `feat/858-componentes-desde-propuesta`
- **PR:** contra `develop`, con `Closes #858`
- **Spec/ADR:** SPEC-046 (AC14); ADR-0011 y ADR-0013; épica #851
- **Dependencias:** #855, #856 y #857 (cerradas y mergeadas)

### Dónde estaba el problema
Tras T34.10 la propuesta del autor quedaba guardada en el artículo, pero la lista de componentes
(`articles.components`) solo se escribía a mano en el modal de ejecución. La spec ya decía que la
lista «se propone desde la propuesta y la persona la confirma», y no existía ni la propuesta ni la
confirmación.

### Qué se hizo y por qué
- `backend/app/platform/component_proposal.py` (nuevo): un modelo lee la propuesta y sugiere los
  componentes; el código acota lo que devuelve. Se eligió un modelo y no una heurística porque los
  nombres de componente son texto libre en cualquier idioma y formato (LaTeX, Markdown, PDF
  extraído). Va por `call_llm` con `resolve_agent_model` y `resolve_agent_temperature` del agente
  `components` (0,1 si no se fija otra). Cada componente debe traer una cita que aparezca
  literalmente (salvo mayúsculas y espacios) en la propuesta o se descarta y se cuenta; `implemented`
  solo con esa cita y cualquier otro valor es `planned`; nombres de 1 a 200 caracteres, sin
  duplicados, máximo 50. La propuesta va delimitada como dato y recortada a 30 000 caracteres.
  `propose()` nunca lanza: un fallo del modelo vuelve como `reason`.
- `backend/app/routers/articles.py`: `GET /articles/{id}/components` (lista vigente, si el tipo
  usa componentes y los límites), `POST .../components/propose` (**no guarda nada**) y
  `PUT .../components` (lo único que escribe `articles.components`; con `based_on` rechaza con 409 una
  lista surgida de una propuesta que cambió entretanto). Todas con `get_project_context`, solo
  autor o administrador, 409 si el artículo está publicado, y 409 si el tipo guardado no usa
  componentes. Si el modelo falla, la propuesta responde 200 con lista vacía y el motivo: no bloquea.
- Sin migración: la propuesta de lista no se persiste y la lista confirmada vive donde ya vivía
  (`articles.components`, migración 0023). Última migración sigue siendo 0024.
- Frontend: `ComponentsFromProposal.jsx` (nuevo) dentro de la tarjeta «Propuesta del autor»: lista
  confirmada, botón «Proponer desde la propuesta», borrador editable marcado «sin confirmar» con la
  cita de cada componente, y «Confirmar lista». Una propuesta nueva remonta el componente
  (`key=uploaded_at`). `ComponentListEditor.jsx` (nuevo) se extrajo de `RunPaperFields.jsx` para
  que el modal y esta sección usen el mismo editor; en la columna estrecha el nombre y el estado
  pasan a dos líneas en vez de aplastar el campo (lo vi en el navegador y lo corregí).
- i18n es/en con paridad: `proposalComponents.*` (Publicaciones) y `…paper.evidence` (plataforma).
  Sin literales nuevos, sin colores literales (tokens en ambos temas).
- SPEC-046 §4: decisiones de T34.7.

Decisiones que la spec no fijaba (anotadas en SPEC-046 §4): modelo y no heurística; cita
literal obligatoria y `implemented` solo con ella; proponer no guarda y el 200 con `reason` ante un
fallo; `based_on` para no confirmar una lista de una propuesta antigua; la lista se ofrece sobre un
artículo ya creado cuyo tipo guardado usa componentes.

### Definition of Done
- [x] AC14 — con una propuesta subida y un artículo de tipo con componentes, la persona pide la
  lista, se le muestra editable y sin confirmar, la corrige y la confirma; nada se guarda ni se usa
  antes (test: tras proponer, `articles.components` no cambia y la ejecución lanza con la lista
  anterior; navegador: el servidor seguía con la lista previa mientras el borrador estaba abierto).
  Subir otra propuesta anula la lista confirmada (test y navegador).

### Verificación
- `tests/test_component_proposal.py` → 23 pasan (modelo simulado; validación, límites, citas,
  fallo del modelo, modelo y temperatura pasados, proyecto ajeno y permisos, 409/422).
- Suite completa (`python -X utf8 -m pytest -q -p no:warnings`, backend/, Windows, 27 min 53 s) →
  3480 pasan, 39 saltados, 7 fallos: los mismos 7 conocidos de `tarea-853.md`.
- `python scripts/validate_specs.py`, `scripts/check_i18n.py`, `check_design_tokens.py`,
  `check_contrast.py` (68 pares AA en claro y oscuro) y `check_async_states.py` → OK.
- `python -X utf8 -m evals.agent_behavior.gate` → ninguna métrica bajo su umbral (replay: no evalúa
  al modelo).
- `npm ci`, `npm run build` y `npm run build:public` → compilan.
- Navegador (Playwright, backend :8858 con SQLite propia, Vite :5858, un Ollama **simulado** en
  :8859 que devuelve una lista fija con un componente inventado; no se probó con un modelo real):
  es y en, claro y oscuro: sin propuesta no aparece la sección; subir la propuesta la muestra con la
  lista confirmada; «Proponer» abre el borrador con 2 componentes, la cita de cada uno y el aviso de
  1 candidato descartado; lo corregido se confirma y el servidor lo guarda; vaciar la lista y
  confirmar da el error de lista obligatoria sin tocar el servidor; sustituir la propuesta deja la
  lista vacía. Con el modelo caído, la propuesta tarda unos 13 s (reintentos del dispatcher), el
  servidor responde 200 con `model_unavailable` y la lista se escribió y confirmó a mano.
  No vi el toast de «modelo no disponible» (la captura se hizo antes de que terminara la espera) ni
  el modo de un artículo de tipo por defecto en la interfaz (cubierto solo por test). Tampoco
  abrí en el navegador el modal de ejecución tras extraer `ComponentListEditor` de
  `RunPaperFields.jsx`: solo compila y pasan los tests estructurales.

### Fuera de alcance / notas
- No hay forma de elegir el tipo en un artículo existente desde su página, y el modal crea el
  artículo al lanzar, así que la propuesta de lista se ofrece sobre artículos ya creados cuyo tipo
  usa componentes. Subir la propuesta antes de lanzar sigue pendiente (ya anotado en #857).
- La cita demuestra que el componente aparece en el texto, no que su estado sea cierto: por eso la
  interfaz muestra la cita y avisa de revisar el estado; el modelo simulado marcó «implementado» un
  componente futuro y la persona lo corrigió a mano.
- Comparte archivos con #859/#860: SPEC-046 §4, catálogos i18n de Publicaciones (`proposal*`),
  `AuthorProposalCard.jsx` y `api/articles.js`; `routers/articles.py` (junto a los endpoints de
  propuesta). No toca `author_proposal.py` ni `ArticleDetailPage.jsx`.
