# Tarea #777 — El mapa de citas cuenta la lista de referencias y corta en «et al.»

## 2026-12-10 — Completada ✅

- **Rama:** `fix/777-mapa-citas-referencias` (desde `origin/develop`)
- **PR:** #779 (`Closes #777`) → `develop`
- **Spec/ADR:** SPEC-035 (AC1: una entrada por afirmación citada), sin cambios de texto
- **Dependencias:** ninguna

### Dónde estaba el problema
`platform/citations.extract_citations` leía el borrador entero, incluida la sección
«## Referencias» del Redactor (`[F1] Harris et al. (2020). …`), y partía las frases en cualquier
punto seguido de espacio.

### Qué se hizo y por qué
- La lista de referencias se aparta con `manuscript.split_references_section`, también en la
  compuerta (`citation_support`) para no marcar `unmapped` sus marcadores.
- `_split_sentences` no corta tras «e.g.», «i.e.», «p. ej.», «cf.», «vs.», «Fig.»; tras «et al.»
  solo corta si sigue una mayúscula.
- `tests/test_citation_claims.py`.

### Verificación
- Suite completa en Windows, con #777 y #778 juntos: 2883 passed, 39 skipped, 2 failed (fallos
  conocidos del entorno: `test_frontend_gate` y `test_no_tracked_databases`).
- Ejecución nueva del paper de ejemplo con ambos arreglos: 37 citas (23 `supported`, 11 `partial`,
  2 `unsupported`, 1 `not_verified`).
- Tests de citas, compuerta y manuscrito: 140 passed.
- Borrador real del Redactor: antes 58 citas, después 38; ninguna afirmación truncada.

### Limitación
Los mapas ya guardados no se recalculan: el cambio aplica a las ejecuciones nuevas.
