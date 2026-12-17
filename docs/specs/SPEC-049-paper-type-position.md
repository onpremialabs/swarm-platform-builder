# SPEC-049: Tipo de paper «posición o visión» (`position_paper`)

- **Estado:** Draft
- **Autor:** Equipo de la plataforma
- **Fecha:** 2026-12-17
- **Épica:** E37 (GitHub Project)
- **ADR relacionado:** ADR-0011 (compuerta con falla cerrada), ADR-0013 (fuentes del autor)
- **Issues de origen:** #845 (lista «posición o visión» entre los tipos a considerar). Relacionadas: SPEC-046 (tipos de paper), SPEC-033 (brief y datos del autor), SPEC-034 (descubrimiento de literatura), SPEC-047 (búsqueda web opcional)

## 1. Problema

El proyecto «Paper científico» tiene hoy tres tipos: estudio empírico (IMRaD), propuesta de diseño y
descripción de sistema (`backend/projects/paper-cientifico/template.yaml:279-410`, SPEC-046). Ninguno
sirve para un documento cuyo valor es **una tesis y un marco conceptual del autor**, apoyados en
evidencia que el autor aporta. Es un género frecuente: artículos de posición, de visión o de
agenda de investigación.

Como referencia de calidad se tomó un artículo real de ese género, «Auditable Agents»
(arXiv:2604.05485, 21 páginas más apéndice). Su estructura es:

1. Tesis explícita y lista de contribuciones.
2. Un marco conceptual propio (cinco dimensiones, tres clases de mecanismos) con definiciones.
3. Evidencia en capas: mediciones y experimentos de los propios autores, presentados como apoyo a la tesis.
4. Trabajo relacionado con una tabla comparativa y la brecha.
5. Vistas alternativas con réplica a cada una.
6. Un artefacto propuesto (una «tarjeta» de seis preguntas) y problemas abiertos.
7. Limitaciones, honestas y específicas, y conclusión.
8. Apéndice con formalización y una demostración.

Qué falla hoy al intentarlo con los tipos existentes (prueba de extremo a extremo del 2026-12-17 y revisión de código):

- **IMRaD** empuja a inventar «Resultados»: ese era el problema que originó SPEC-046.
- **Propuesta de diseño** y **descripción de sistema** están pensados para algo que se construye; no tienen
  tesis, vistas alternativas ni problemas abiertos, y el Revisor puntúa «el diseño es coherente», no «la
  tesis está sostenida».
- Las secciones declaran un solo `origin` (`literature` o `author`; `template.yaml:296-330`). En un
  artículo de posición, «Vistas alternativas» mezcla ambos: la objeción viene de la literatura y la
  réplica, del autor.
- Un modelo pequeño pone en el borrador afirmaciones y cifras que el autor no dio (prueba de extremo a
  extremo: atribuciones erróneas y una capacidad inventada), y en este género la tentación es mayor: la
  evidencia son cifras de las propias herramientas del autor.
- No hay soporte demostrado para fórmulas, definiciones y demostraciones, ni para apéndices.

## 2. Objetivos / No-objetivos

- **Objetivos:**
  - Un tipo `position_paper` declarado en `template.yaml`, con sus secciones, orígenes, sub-preguntas, instrucciones del Redactor, rúbrica del Revisor y criterios de la compuerta.
  - Que la **tesis** y las **contribuciones** sean explícitas y comprobables, y que cada contribución se corresponda con una sección.
  - Que las **vistas alternativas** lleven siempre una réplica, y que las **limitaciones** sean específicas.
  - Que toda cifra o afirmación cuantitativa tenga origen (propuesta del autor, tablas confirmadas, log de resultados), igual que en SPEC-046.
  - Que el contenido formal que el autor aporta (definiciones, fórmulas, demostraciones, figuras) no lo reescriba el modelo.
  - Datasets EDD golden y regressions del tipo.
- **No-objetivos:**
  - Inventar la tesis, el marco o la evidencia: son del autor y entran por la propuesta y los datos del autor.
  - Generar figuras, diagramas o experimentos.
  - Demostrar o verificar teoremas, o comprobar que una fórmula sea correcta.
  - Otros tipos (revisión de literatura, protocolo, caso de estudio): son decisiones aparte.
  - Maquetación a dos columnas o plantillas de congreso.

## 3. Criterios de aceptación (Given/When/Then)

- [ ] **AC1** — *Given* el proyecto Paper científico *When* se pide el catálogo de tipos *Then* incluye `position_paper` con su nombre, secciones y reglas, y el tipo por defecto no cambia.
- [ ] **AC2** — *Given* el tipo `position_paper` *When* se redacta *Then* el borrador sigue, en este orden, las secciones declaradas `[NEEDS CLARIFICATION: ¿cuáles y con qué títulos? Propuesta: resumen, introducción y tesis, marco propuesto, evidencia, trabajo relacionado, vistas alternativas, problemas abiertos, limitaciones, conclusión, referencias]`, y no tiene sección de resultados.
- [ ] **AC3** — *Given* un borrador `position_paper` *When* corre la compuerta *Then* el criterio `thesis` exige una tesis declarada de forma explícita en la introducción (una frase marcada como tal) y una lista de contribuciones numerada, y cada contribución se corresponde con una sección; si falta una de las dos cosas, es `blocking`.
- [ ] **AC4** — *Given* la sección de vistas alternativas *When* se evalúa *Then* cada objeción tiene una réplica del autor y al menos una objeción cita una fuente externa `[NEEDS CLARIFICATION: ¿cuántas objeciones mínimas?]`; una objeción sin réplica es `blocking`.
- [ ] **AC5** — *Given* la sección de limitaciones *When* se evalúa *Then* contiene limitaciones específicas del trabajo (no frases genéricas como «hace falta más investigación»), y el Revisor lo puntúa con un criterio propio; la compuerta lo informa como advertencia.
- [ ] **AC6** — *Given* una sección con `origin: mixed` *When* se redacta *Then* el Redactor recibe fuentes externas para la parte de literatura y el material del autor para la parte propia, no añade hechos que ninguno de los dos contenga, y la compuerta atribuye cada afirmación a su origen. `[NEEDS CLARIFICATION: ¿se añade `mixed` al esquema de SPEC-046, o se separa la sección en dos?]`
- [ ] **AC7** — *Given* una cifra o afirmación cuantitativa en el borrador *When* corre la compuerta *Then* es `blocking` si no viene de la propuesta del autor, de una tabla confirmada, del log de resultados o del fragmento citado (criterio `unsourced_figures` de SPEC-046/AC17, activado para este tipo).
- [ ] **AC8** — *Given* la sección de evidencia *When* el autor no aportó datos *Then* se escribe «evidencia no aportada por el autor» en vez de inventarla, y la compuerta lo marca.
- [ ] **AC9** — *Given* una propuesta del autor con definiciones, fórmulas o demostraciones en LaTeX *When* se compone el manuscrito *Then* esos bloques pasan **literales**, sin llamada al modelo, y aparecen en el `.tex` exportado; si un bloque no se puede leer, se avisa en vez de omitirlo. `[NEEDS CLARIFICATION: ¿alcance de la primera versión? Propuesta: bloques `equation`, `definition`, `theorem`, `proof` de LaTeX; Markdown con `$…$` queda para después]`
- [ ] **AC10** — *Given* un apéndice aportado por el autor *When* se compone el manuscrito *Then* se coloca tras las referencias, como sección opcional de origen `author`, sin reescritura. `[NEEDS CLARIFICATION: ¿cabe en la primera versión?]`
- [ ] **AC11** — *Given* el Revisor con el tipo `position_paper` *When* evalúa *Then* aplica: la tesis es clara y está sostenida por el marco y la evidencia, la brecha respecto al trabajo relacionado es explícita, las vistas alternativas se rebaten con argumentos y no solo se enumeran, y las limitaciones son específicas. Ninguno puntúa resultados.
- [ ] **AC12** — *Given* los datasets EDD del tipo *When* corre el gate *Then* hay un `golden` que pasa y un `regressions` que falla con: una tesis ausente, una objeción sin réplica, una cifra sin origen y una sección de resultados.
- [ ] **AC13** — *Given* el tipo `position_paper` sin propuesta del autor y sin descripción *When* se intenta lanzar *Then* se pide una antes de ejecutar y no corre ningún agente (como SPEC-046/AC20).

## 4. Diseño propuesto

- **Plantilla.** Un nuevo bloque `position_paper` en `paper_types.types` de `template.yaml`, validado al cargar por
  `platform/projects/paper_types.py` (los errores salen al cargar, no a mitad de la ejecución). Secciones propuestas, con
  `origin` como en SPEC-046:

  | Sección | `origin` | Nota |
  |---|---|---|
  | Resumen | `summary` | solo resume las demás |
  | Introducción y tesis | `author` | tesis y contribuciones, marcadas |
  | Marco propuesto | `author` | definiciones y fórmulas, literales |
  | Evidencia | `author`, `measurements` | tablas del autor; sin datos → «no aportada» |
  | Trabajo relacionado y brecha | `literature` | |
  | Vistas alternativas y réplica | `mixed` | objeción de fuentes, réplica del autor |
  | Problemas abiertos | `author` | |
  | Limitaciones | `author` | específicas |
  | Conclusión | `summary` | |
  | Referencias | `bibliography` | |

- **Esquema.** `origin: mixed` es una extensión del esquema de SPEC-046 (AC6). Alternativa más simple que se
  evaluará en la clarificación: dos secciones, «Objeciones» (`literature`) y «Réplica» (`author`).
- **Compuerta.** Criterios nuevos `thesis` y `alternative_views` en `platform/publication_gate/`, registrados como
  los demás; `unsourced_figures: true` para el tipo (SPEC-046/AC17).
- **Contenido formal del autor.** Un módulo hermano de `author_tables.py` (`author_formal.py`) extrae bloques LaTeX de la
  propuesta y los inserta sin pasar por el modelo; el exportador LaTeX ya sabe insertar figuras (`paper_latex.py:195`) y
  se extiende a estos bloques, respetando `tex_safety.py`, que bloquea comandos peligrosos.
- **Prompts y perfiles.** Instrucciones del Redactor y rúbrica del Revisor en el propio tipo, y bloque «Tipos de paper»
  en los perfiles, como en T34.6.
- **Sin cambios de esquema de base de datos** en principio; si hiciera falta guardar los bloques extraídos, migración
  Alembic y actualización de `data-retention.md`.
- **Dependencias.** La evidencia del autor entra por la propuesta (T34.10), las tablas (T34.8) y el log de resultados
  (SPEC-033/T21.3), que hoy está en curso.

## 5. Riesgos y mitigaciones

| Riesgo | Impacto | Mitigación |
|--------|---------|------------|
| El modelo inventa evidencia que respalde la tesis | El paper afirma datos falsos con aspecto de respaldo | Origen declarado por sección, `unsourced_figures`, «evidencia no aportada» (AC7, AC8) |
| La tesis o las contribuciones salen vagas | El documento no cumple su función | Criterio `thesis` bloqueante y rúbrica del Revisor (AC3, AC11) |
| Réplicas de relleno a las objeciones | Vistas alternativas sin sustancia | Rúbrica, dataset de regresión y revisión humana (AC4, AC11, AC12) |
| El modelo reescribe fórmulas o demostraciones y las rompe | Contenido formal erróneo | Inserción literal sin modelo, aviso si no se lee (AC9) |
| LaTeX del autor con comandos peligrosos | Ejecución de código al compilar | `tex_safety.py` y test estructural existentes |
| Un modelo pequeño no sostiene un texto largo | Calidad baja (21 páginas frente a ~4 de la prueba) | Tipo probado con un modelo grande antes de darlo por bueno; aviso de longitud por modelo `[NEEDS CLARIFICATION: ¿se limita la longitud objetivo?]` |
| Falsa sensación de rigor por la forma del documento | Un position paper bien formateado pero sin sustancia | La plataforma ayuda a redactar y verificar; el mérito intelectual es del autor, y se declara así |

## 6. Plan de pruebas

- AC1, AC2: unitarios del catálogo y del orden de secciones (como `test_paper_types_catalog`).
- AC3, AC4, AC5: unitarios de los criterios de compuerta con borradores con y sin tesis, objeción sin réplica y limitación genérica.
- AC6: unitarios del contexto del Redactor por origen, incluida la sección mixta.
- AC7, AC8: unitarios con cifra con y sin origen y sin datos del autor.
- AC9, AC10: unitarios de extracción y de inserción literal; compilación de un `.tex` con una ecuación y una demostración de prueba.
- AC11, AC12: unitarios del prompt del Revisor y `python -m evals.agent_behavior.gate`.
- AC13: integración: sin propuesta ni descripción no se lanza.
- Manual: una ejecución real con un modelo grande usando como propuesta un artículo de referencia, y comparación sección por sección; **no** con el modelo de 9B, que no sostiene este tipo de texto.

## 7. Impacto operativo / observabilidad

- El tipo es aditivo: los proyectos y artículos existentes no cambian.
- La traza de explicabilidad (T9.1) registra el tipo y el origen de cada sección, como en SPEC-046.
- Posible migración y entrada en `data-retention.md` si se guardan los bloques formales.
- Rollback: quitar el bloque de la plantilla; los artículos ya creados con el tipo conservan su texto.

## 8. Backlog (sincronización SDD)

```yaml
# sdd-sync v1
epic:
  id: E37
  title: Tipo de paper «posición o visión»
  area: area/backend
tasks:
  - id: T37.1
    title: Bloque `position_paper` en la plantilla, con validación al cargar y el origen mixto
    sev: high
    depends_on: []
    acceptance: [AC1, AC2, AC6]
  - id: T37.2
    title: Criterios de compuerta de tesis, vistas alternativas y limitaciones
    sev: high
    depends_on: [T37.1]
    acceptance: [AC3, AC4, AC5]
  - id: T37.3
    title: Cifras con origen y evidencia no aportada en el tipo
    sev: high
    depends_on: [T37.1]
    acceptance: [AC7, AC8, AC13]
  - id: T37.4
    title: Bloques formales del autor (definiciones, fórmulas, demostraciones) y apéndice, insertados sin modelo
    sev: medium
    depends_on: [T37.1]
    acceptance: [AC9, AC10]
  - id: T37.5
    title: Perfiles, rúbrica del Revisor y datasets EDD del tipo
    sev: medium
    depends_on: [T37.2, T37.3]
    acceptance: [AC11, AC12]
```
