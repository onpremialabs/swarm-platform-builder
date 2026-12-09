# Tarea #749 — El Redactor añade resultados estadísticos («p < 0.05», «estadísticamente significativo») que ninguna fuente contiene

## 2026-12-09 09:20 — Completada ✅

- **Rama:** `fix/749-estadistica-sin-respaldo` (desde `origin/develop`)
- **PR:** pendiente de número (`Closes #749`)
- **Spec/ADR:** SPEC-035 (soporte de citas), mismo patrón que #740 (`citation_attribution`)
- **Dependencias:** ninguna

### Dónde estaba el problema
El prompt del Redactor (`adapters/redactor.py`, `_DEFAULT_TEMPLATE_ES/EN`) no decía nada sobre estadística y
nada comprobaba, tras escribir, que las cifras del texto estuvieran en las fuentes. El criterio
`citation_support` solo mide solape de palabras (y el juez es opcional), así que quedó `not_verified` sin
señalar el valor p inventado.

### Qué se hizo y por qué
- `app/platform/statistical_support.py` (nuevo): `check_statistical_support(draft, citation_map, fragments)`,
  determinista, sin E/S. Por frase, contra los fragmentos que cita (`[F#]`) o, si no cita, contra todos,
  devuelve hallazgos `p_value`, `significance_claim` y `number` (porcentajes, decimales y enteros >= 10; no
  cuentan años, marcadores ni numeración). Compara contra el texto completo del fragmento, no solo el extracto.
- `adapters/redactor.py`: tras generar, registra los hallazgos en `citation_check["unsupported_statistics"]`
  (traza) y los avisa en el log. No bloquea ni reescribe (es heurístico), igual que #740. El prompt ES/EN gana
  un párrafo «ESTADÍSTICA/STATISTICS» que prohíbe afirmar significación o cifras ausentes de la evidencia.
- `tests/test_statistical_support.py` (nuevo).
- No se tocan `citation_style.py`, `manuscript.py` ni el Formateador (PR #751).

### Definition of Done
- [x] Comprobación determinista de cifras/valores p sin respaldo (aviso en traza) — `check_statistical_support` + `citation_check["unsupported_statistics"]`. En la compuerta no se añade criterio: el aviso queda en la traza del Redactor.
- [x] El prompt del Redactor prohíbe afirmar significación estadística no presente en la evidencia — párrafo nuevo en ambas plantillas.
- [x] Test con un borrador con «p < 0.05» sin respaldo — `test_valor_p_sin_respaldo_se_senala`.

### Verificación
- `DEBUG=true SECRET_KEY=ci-secret-not-for-prod python -m pytest -q` (desde `backend/`) → 188 passed en el subconjunto afectado (redactor, citas, abstención, pipeline, i18n) más `tests/test_statistical_support.py`.

### Fuera de alcance / notas
- Una cifra derivada por el autor (un cálculo) o escrita en otro formato puede salir como aviso: es deliberado, no bloquea.
- Llevar el aviso a un criterio de la compuerta queda como seguimiento si se quiere que bloquee.
