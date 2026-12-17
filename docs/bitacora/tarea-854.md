# Tarea #854 — T34.3: secciones, sub-preguntas y compuerta según el tipo

## 2026-12-16 19:26 — Completada (AC10 y AC20 solo en parte)

- **Rama:** `feat/854-secciones-por-tipo`
- **PR:** contra `develop`, con `Closes #854`
- **Spec/ADR:** SPEC-046 (AC4, AC5, AC6, AC9, AC10, AC12, AC20); ADR-0011, ADR-0013; épica #851
- **Dependencias:** #853 (cerrada, PR #872)

### Dónde estaba el problema
El tipo de paper ya viajaba en `AgentState` (T34.2), pero nadie lo leía: `subqueries.py` preguntaba
por problema, método, resultados y limitaciones; `redactor.py` pedía IMRaD; `draft_integrity` y
`publication_gate/structure.py` exigían `gate.structure`; `investigador._min_sources` usaba siempre
`research.min_sources`. Un artículo marcado como propuesta se redactaba y se juzgaba como IMRaD.

### Qué se hizo y por qué
- `platform/paper_type_rules.py` (nuevo): único sitio que resuelve el tipo, sus secciones y la
  declaración en la cabecera. El tipo por defecto resuelve a `None`, y con `None` cada pieza hace
  lo de siempre (AC3). No nombra ningún tipo.
- `capabilities/subqueries.py` e `investigador.py`: sub-preguntas declaradas del tipo, cobertura
  sobre sus secciones de literatura, `min_sources_for(tipo)` y oferta de búsqueda por sección sin
  evidencia. `use_cases.py` la publica como evento `coverage_gap`.
- `redactor.py`: prompt con las secciones del tipo en orden, el origen de cada una, las prohibidas,
  `writer_instructions` y el material del autor delimitado como dato. Sustituye a la plantilla
  IMRaD y se añade también a la de corrección, a una plantilla propia y a la ampliación.
- `draft_integrity.py`, `prompt_trim.py`: las secciones obligatorias y la prioridad de recorte son
  las del tipo. Sin esto, todos los fragmentos de una sección nueva contaban como «sin sección».
- `publication_gate/{structure,gate,service}.py`: estructura del tipo (orden, opcionales,
  prohibidas, declaración), tipo nombrado en el informe y `uncovered_sections`.
- `formateador.py`, `publicador.py`: ponen «**Tipo de paper:** …» en la cabecera.
- `revisor.py`: recibe las secciones del tipo y las que no debe pedir. Sin esto, devolvería una
  propuesta por no tener resultados. La rúbrica por tipo (AC19) no está.
- `paper_run.py`: 422 `description_required` para un tipo distinto del por defecto sin descripción.
- `routers/agents.py`: la comprobación de RAG al lanzar un plan usa el mínimo del tipo.
- `frontend` (`gate.js`, catálogos es/en): el criterio pasa a llamarse «Estructura del tipo»; el
  panel nombra el tipo y las secciones sin evidencia.
- SPEC-046 §4 y el comentario de `template.yaml`.

Decisiones que la spec no fijaba: están en SPEC-046 §4, «Reglas por tipo». Además, el aviso de
`coverage_gap` y `search_offer` solo existen en los tipos nuevos: el de por defecto no declara qué
secciones necesitan fuentes, y AC3 pide dejarlo igual.

### Definition of Done
- [x] AC4 — el borrador se pide con esas secciones y sin resultados; la compuerta bloquea ausente,
  desordenada o resultados. Probado con LLM simulado: que un modelo real las respete lo medirán los
  datasets de T34.6.
- [x] AC5 — igual, para `system_description`.
- [x] AC6 — secciones del tipo en el Publicador y al reevaluar, informe con el tipo, prohibidas por
  título en es y en, opcional fuera de sitio, cabecera. Con `gate_enforce: false` pasa a revisión,
  pero la exportación sigue siendo borrador.
- [x] AC9 — las sub-preguntas son las declaradas; ninguna de resultados.
- [ ] AC10 — **parcial**: el backend informa, ofrece las consultas, no se pausa, lista la sección en
  el informe y mantiene la abstención. La oferta **en la interfaz** es de T34.5; hoy el evento
  `coverage_gap` no lo pinta ninguna pantalla y la búsqueda se lanza desde Documentos.
- [x] AC12 — el mínimo del tipo, o el del proyecto. Ningún tipo de la plantilla declara uno hoy; se
  probó con una plantilla modificada en el test.
- [ ] AC20 — **parcial**: origen de cada sección en el prompt, descripción y componentes como
  material, y 422 sin descripción. Falta: la **propuesta subida** (T34.10), así que hoy sin
  descripción no se lanza aunque en el futuro bastará la propuesta; pedirla en la interfaz antes de
  lanzar (T34.5); y «no añade hechos» y «no declarada» dependen del prompt, sin verificar con un
  modelo (T34.6).

AC3, anotado en la bitácora 853 para volver a comprobarlo: con sin tipo o el de por defecto, las
sub-preguntas, el prompt del Redactor y el informe de la compuerta son los de antes (hay tests).

### Verificación
- `DEBUG=true SECRET_KEY=ci-secret-not-for-prod python -X utf8 -m pytest -q -p no:warnings -p no:logging` (backend/, Windows) → 3398 pasan, 39 saltados, 7 fallos y 18 errores. Los 7 fallos son los mismos de `origin/develop` en Windows (bitácora 853: lints de frontend, `gate.test.mjs`, base de desarrollo). Los 18 errores eran de `caplog`, que desactivé yo con `-p no:logging`; esos 9 archivos, repetidos sin esa opción → 200 pasan
- `tests/test_paper_type_{behaviour,investigador,run}.py` → 84 pasan
- `python scripts/validate_specs.py` → specs válidas
- `python scripts/check_i18n.py` → paridad es/en, sin literales nuevos
- `npm run build` y `npm run build:public` (frontend/) → correctos
- `python -m evals.agent_behavior.gate` → ninguna métrica bajo su umbral (replay: no evalúa al modelo)
- Sin prueba manual ni en `live`, y sin mirar el panel en un navegador.

### Fuera de alcance / notas
- `test_paper_type_run.py` (T34.2) se ajustó: las ejecuciones con un tipo nuevo ahora necesitan
  descripción.
- Rúbrica del Revisor por tipo y datasets EDD: T34.6. Tabla de estado: T34.4. Tablas del autor y
  «mediciones»: T34.8. Cifras sin origen: T34.9.
- La sección opcional depende hoy de que el modelo vea mediciones en el material del autor.
