# SPEC-046 — Checklist de calidad de requisitos

Comprueba si la spec está bien escrita, no si el código funciona. Marcado: la spec ya lo
responde. Sin marcar: falta o se contradice (con la nota de qué).

- **Creado:** 2026-12-13
- **Spec:** `docs/specs/SPEC-046-paper-types-proposal-and-system.md`
- **Profundidad:** revisión previa a Ready

## Completitud

- [x] CHK001 ¿Está definido qué secciones tiene cada tipo nuevo y en qué orden? [Spec §3 AC4, AC5]
- [x] CHK002 ¿Está definido qué pasa con ejecuciones y artículos sin tipo? [Spec §3 AC3]
- [x] CHK003 ¿Está definido qué criterios aplica el Revisor en cada tipo? [Gap, AC1] — Resuelto; antes: aC1 exige que existan, ningún texto dice cuáles.
- [x] CHK004 ¿Cada tipo declara qué secciones necesitan fuentes externas? [Gap, AC1, AC10] — Resuelto; antes: aC10 usa «sección que necesita fuentes externas» sin definirla.
- [x] CHK005 ¿Está definido cómo se asigna cada tabla del autor a una sección? [Gap, AC15] — Resuelto; antes: «la sección que le corresponde» no tiene regla.
- [x] CHK006 ¿Está definido si `design_proposal` exige, admite o ignora la lista de componentes? [Gap, AC7, AC8]
- [x] CHK007 ¿Está definido si se puede elegir el tipo al lanzar con un plan del planificador? [Gap, AC2, SPEC-043]

## Claridad

- [x] CHK008 ¿Está definido qué cuenta como «medición», de la que dependen las secciones opcionales? [Ambiguity, AC4, AC5]
- [x] CHK009 ¿Está definido cuándo dos cifras son la misma (coma o punto decimal, porcentaje, redondeo, miles)? [Ambiguity, AC17]
- [x] CHK010 ¿Las exclusiones de AC17 cubren recuentos propios del texto («4 fases», «3 modos»)? [Ambiguity, AC17] — Resuelto; antes: hoy bloquearían.
- [x] CHK011 ¿Están cuantificados los «límites de tamaño» de componentes y propuesta? [Clarity, Spec §5]
- [x] CHK012 ¿Está definido cuál es el mínimo de fuentes cuando el tipo no lo declara? [Spec §3 AC12]

## Consistencia

- [x] CHK013 ¿Concuerda AC6 («sección ausente bloquea») con las secciones opcionales de AC4 y AC5? [Conflict] — Resuelto; antes: aC6 no menciona las opcionales ni su posición.
- [x] CHK014 ¿Concuerda el no-objetivo «la entrada propuesta del autor, aquí solo se consume» con AC16, que extrae tablas y las hace revisar? [Conflict, §2]
- [x] CHK015 ¿Las dependencias del backlog reflejan que AC4 usa AC15? [Conflict, §8] — Resuelto; antes: t34.3 no depende de #841 y su AC4 exige tablas de la propuesta.
- [x] CHK016 ¿Está definido si `system_description` prohíbe alguna sección, como sí hace la propuesta? [Gap, AC6]
- [x] CHK017 ¿Es coherente la regla de cifras sin origen con la prevista en SPEC-033? [Spec §4]

## Criterios medibles

- [x] CHK018 ¿Pueden verificarse de forma determinista las tablas de estado y del autor? [Spec §3 AC7, AC15]
- [x] CHK019 ¿Está nombrada la métrica EDD que detecta un componente `planned` descrito como disponible? [Gap, AC11, DoR de evaluación]
- [x] CHK020 ¿Hay un criterio medible para el objetivo de parecerse a un paper real de su tipo? [Gap, §2] — Resuelto; antes: solo comparación manual.

## Escenarios y casos límite

- [x] CHK021 ¿Está definido el comportamiento ante una tabla ilegible o mal extraída? [Spec §3 AC15, AC16]
- [x] CHK022 ¿Está definido qué pasa al reejecutar solo una parte del flujo con otro tipo, conservando el borrador anterior? [Gap, AC13]
- [x] CHK023 ¿Está definido el recorrido de revisión de tablas: cuándo ocurre, qué se guarda y si se puede retomar? [Gap, AC16]

## Seguridad y datos

- [x] CHK024 ¿Se trata la propuesta como entrada no confiable y sin egress nuevo? [Spec §5]
- [x] CHK025 ¿Está definida la retención de las tablas extraídas y sus correcciones? [Gap, §5] — Resuelto; antes: solo se menciona la lista de componentes.
