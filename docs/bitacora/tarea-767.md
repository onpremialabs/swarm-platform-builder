# Tarea #767 — El PDF sale con títulos en inglés («Abstract», «Contents», «and») aunque el paper está en español

## 2026-12-09 16:50 — Completada ✅

- **Rama:** `fix/767-babel-idioma-paper` (desde `origin/develop`)
- **PR:** pendiente de número al abrirla → `develop`
- **Spec/ADR:** SPEC-044 (exportador LaTeX), sin cambios de contrato
- **Dependencias:** ninguna

### Dónde estaba el problema
`backend/app/modules/agents/adapters/paper_latex.py`: el preámbulo solo cargaba `inputenc` y
`fontenc`, sin `babel`. LaTeX imprimía en inglés «Abstract» y «Contents». El artículo no guarda idioma
(`ArticleModel` no tiene columna; ni `template.yaml` ni el proyecto lo declaran).

### Qué se hizo y por qué
- `paper_latex.py`: `build_latex_export(..., language=None)`. El preámbulo que la plataforma añade a
  toda plantilla (`_PREAMBLE_TAIL`, así que también a las del catálogo) carga
  `\usepackage[<babel>]{babel}`. Mapa: es→spanish, en→english, pt→portuguese, fr→french, de→ngerman,
  it→italian, ca→catalan. `normalize_language` acepta `es-MX`/`ES`; vacío o no soportado cae en el defecto.
- **Valor por defecto documentado: `es`** (`DEFAULT_LANGUAGE`). Es el defecto que ya usa el perfil del
  Redactor (`output_language`, default `es`; `redactor.py` hace `or "es"`), así que no se inventa uno.
- `routers/articles.py`: `_article_language` toma el `output_language` del perfil `redactor` del proyecto
  del artículo (el idioma en que se escribió el texto) y se lo pasa al exportador. Sin proyecto o sin
  perfil devuelve `None` → defecto.
- El título de la bibliografía (`\refname`) sigue ahora al idioma (antes seguía al estilo: IEEE en
  español salía «References»).
- Goldens `tests/golden/generic_*.tex` y el hash de `main.tex` en el manifest se regeneraron: el cambio
  del preámbulo es intencionado.

### Definition of Done
- [x] El idioma del artículo/proyecto elige el paquete de idioma del `.tex` — `language` → `babel`.
- [x] Sin idioma declarado hay un defecto documentado — `es`, arriba y en el docstring.
- [x] Test del preámbulo y compilación con TeX donde haya motor — `test_paper_latex.py` (paquete por
  idioma, plantilla de catálogo, `\refname`, resolución desde el perfil) y `test_compilacion_real*`.

### Verificación
- MiKTeX 25.12 en el PATH. Compilación manual de un `.tex` con `babel spanish`: el PDF sale con
  «Resumen», «Índice» y «Referencias».
- `python -m pytest -q tests/test_paper_latex.py tests/test_export_template_catalog.py tests/test_article_latex_export_api.py tests/test_latex_compile.py tests/test_latex_package_zip.py tests/test_autores_contrato_759.py` → todo verde.
- Suite completa (Windows, MiKTeX): 2839 passed, 39 skipped, 2 failed: `test_frontend_gate` (aviso de autoaprobación, node/CRLF) y `test_no_tracked_databases` (WinError 32), ajenos a este cambio.

### Notas
- **Primera compilación:** la primera vez, el sandbox de `latex_compile` (sin red/entorno de usuario)
  falló con `Package babel Error: Unknown option 'spanish'` porque MiKTeX aún no tenía instalado
  `babel-spanish`; la compilación manual lo instaló a demanda y desde entonces pasa. En un servidor
  sin red hay que preinstalar `babel-spanish` (el Dockerfile con TeX Live necesita `texlive-lang-spanish`
  y `texlive-lang-european`/`-portuguese`; añadidos a `backend/Dockerfile`, sin construir la imagen).
- **Fuera de alcance:** el «and» entre autores de la bibliografía y «URL» los escribe `plainnat.bst`
  (BibTeX, fijo en inglés); `babel` no los traduce. Haría falta un `.bst` propio.
- El idioma no se guarda en el artículo; si se quisiera por artículo haría falta una migración.
