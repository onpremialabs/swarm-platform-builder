# Tarea #572 — T27.5 Regla: solo borradores sin aprobación y marca de agua, también en paper.tex, paper.bib y paper.pdf de SPEC-044

## 2026-12-01 10:30 — Completada ✅

- **Rama:** `feat/572-borradores-marca-de-agua`
- **PR:** la abierta desde esta rama contra `develop` (`Closes #572`)
- **Spec/ADR:** SPEC-039 AC4 (§3, §4 «Regla de borradores», §5 riesgo «Exportar borradores como si fueran finales»), SPEC-044 (AC8, AC15, Clarifications 2026-12-01), SPEC-032 (compuerta), ADR-0011 (una sola puerta a `published`)
- **Dependencias:** #702 (mergeada)

### Dónde estaba el problema
`backend/app/routers/articles.py`: `get_article_paper_tex`, `get_article_paper_bib` y `get_article_paper_pdf`
(vía `_latex_export`) servían el manuscrito a **cualquier** persona que pudiera ver `/paper`, estuviera el
artículo aprobado o no y con la compuerta que tuviera, y sin ninguna marca. Un borrador salía indistinguible
de un paquete final.

### Definición de «final» (no se inventa ningún estado)
Del código de SPEC-032: el Publicador deja el artículo `in_review` con informe de compuerta (o `draft` /
`requires_human_review` con bloqueantes); la persona autora aprueba (`approve`) o designa revisor
(`assign-reviewer`), y solo entonces `assign_published` lo pasa a `published` (ADR-0011, único punto).

**Paquete final = `status == published` Y compuerta sin bloqueantes vigente** (si la plantilla del proyecto
declara `gate:`: hay informe, describe el texto actual —`is_current`— y `passed`). Todo lo demás es borrador:
`draft`, `in_review`, `approved` sin publicar, `rejected`, `requires_human_review`, o `published` con informe
ausente, obsoleto (texto editado tras la compuerta) o con bloqueantes. Un proyecto sin `gate:` solo exige la
aprobación. Es deliberadamente más estricto que `PUBLICATION_GATE_ENFORCE=false` (que permite publicar con
bloqueantes): AC4 dice «compuerta bloqueante», y un paquete final con bloqueantes vigentes es justo el riesgo
que la spec quiere evitar.

### Qué se hizo y por qué
- `backend/app/platform/publication_gate/export_mode.py` (nuevo): `decide_export_mode(status, gate_required, gate)`,
  función **pura** (sin LLM/BD/red) → `ExportMode(mode, reasons)`; motivos estables `not_approved`,
  `no_gate_report`, `gate_stale`, `gate_blockers`. Contrato en el docstring; es lo que reutilizarán el `.zip`
  (T27.1) y el `.docx` (T27.3). No recibe nada que venga del cliente.
- `backend/app/modules/agents/adapters/paper_latex.py`: `build_latex_export(draft=...)`. Borrador: comentario
  `% BORRADOR` al inicio del `.tex`, `\usepackage{draftwatermark}` + `\SetWatermarkText{BORRADOR}` en el
  preámbulo (marca en cada página), cabecera `% BORRADOR ...` en el `.bib` (comentario válido en BibTeX) y
  bibliografía `references-borrador`, de modo que `.tex` y `.bib` descargados siguen compilando juntos con el
  sufijo en el nombre. Los textos de la marca son constantes: nada del artículo entra en ellos (sin inyección).
  `draftwatermark` forma parte de `texlive-latex-extra`, que el Dockerfile ya instala: **no se cambia el Dockerfile**.
- `backend/app/routers/articles.py`: `_export_mode` (carga el informe vigente y llama a la decisión);
  `_latex_export` ahora devuelve `(export, mode)` y responde **409** `{code: "draft_only", reasons, message}` si
  el artículo no es final y no vino `?draft=true`. `paper.tex/.bib/.pdf` aceptan `draft` (solo
  **consentimiento**: no existe parámetro ni cabecera para pedir «final»; `?final=true` y `X-Export-Mode` no
  existen para el servidor). Con `draft=true` sobre un artículo ya final se sirve el final sin marca. El nombre
  lleva `-borrador` (`_download_name(..., draft)`). `/exports` añade `mode` y `reasons` (también en la rama
  «solo pdf») y no da 409: describe.
- Frontend (`ArticleDetailPage.jsx`, `api/articles.js`, `i18n/{es,en}.json`): en modo `draft` los botones dicen
  «Descargar borrador (.tex/.bib/.pdf)», llaman con `draft=true` y la tarjeta muestra un aviso con los motivos;
  en `final` queda como antes. Se recarga el modo si cambia el estado del artículo (aprobar/publicar).
- `docs/specs/SPEC-044-...md`: nota breve en Clarifications y en AC8/AC15 diciendo que quedan sujetas a AC4 de
  SPEC-039. SPEC-039 **no** se toca: la implementación no la contradice.
- Tests existentes ajustados solo por el cambio de comportamiento: `test_article_latex_export_api.py` — el
  informe falso de compuerta ahora es vigente y sin bloqueantes (antes solo traía `sources`; con la regla
  nueva un publicado sin compuerta limpia es borrador) y `/exports` incluye `mode`/`reasons`.
  `test_article_pdf_api.py` no necesitó cambios (reutiliza esos fixtures).

### Definition of Done
- [x] **AC4** — artículo sin aprobación humana o con compuerta bloqueante → las descargas `paper.tex`, `paper.bib`
  y `paper.pdf` se rechazan como «final» (409 sin `?draft=true`) y solo se permite el borrador con marca de agua
  «BORRADOR» (`tests/test_export_draft_rule.py`). La regla es una única función reutilizable para `.zip`/`.docx`.

### Verificación
- `python -m pytest -q tests/test_export_draft_rule.py tests/test_article_latex_export_api.py tests/test_article_pdf_api.py` → 96 passed (con tests de paper_latex).
- `DEBUG=true SECRET_KEY=ci-secret-not-for-prod python -m pytest -q` (suite completa, una sola ejecución) → 2436 passed, 39 skipped; `test_no_tracked_databases::test_a_fresh_dev_database_is_created_and_migrated` falla por el WinError 32 ya conocido (ajeno) y se excluyó con `--deselect` en la ejecución final.
- `npm run build`, `npm run build:public` → OK.
- `python scripts/check_i18n.py`, `check_async_states.py`, `check_design_tokens.py`, `validate_specs.py` → OK.

### Fuera de alcance / notas
- **No verificado:** compilación real con TeX Live (no hay motor aquí; el PDF se simula), que la marca de agua
  se vea en el PDF (escala/ángulo por defecto de `draftwatermark`, sin ajustar), y la interfaz en navegador.
- La compuerta exige informe vigente: un artículo editado tras publicarse pasa a borrador hasta reevaluarlo.
- `.zip` (T27.1) y `.docx` (T27.3) deben llamar a `decide_export_mode`; aquí no existen aún.
