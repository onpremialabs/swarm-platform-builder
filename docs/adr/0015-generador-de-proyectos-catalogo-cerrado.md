# ADR-0015: Un modelo propone proyectos desde un catálogo cerrado; la plataforma los construye y una persona los aprueba

- **Estado:** Propuesto
- **Fecha:** 2026-12-10
- **Decisores:** Equipo de plataforma
- **Specs relacionadas:** [SPEC-045](../specs/SPEC-045-project-agent-harness-generator.md); se apoya en [SPEC-043](../specs/SPEC-043-agent-planner.md)
- **ADR relacionados:** [ADR-0005](0005-nocode-architecture.md) (proyectos como datos), [ADR-0011](0011-publication-gate-fail-closed.md) (falla cerrada)

## Contexto

Queremos que una persona describa una necesidad y obtenga un proyecto listo para usar: sus
agentes y su **harness**, es decir, los controles que rodean al modelo (bucle de revisión,
aprobación humana, abstención por falta de fuentes, compuerta de publicación).

Hoy un proyecto con controles solo se crea escribiendo un `template.yaml` en el repositorio,
y lo revisa una persona en una PR. Si esa plantilla la propone un modelo, desaparece esa
revisión y aparecen dos riesgos:

- **Ejecución de código.** La plantilla nombra la función Python de cada agente
  (`entrypoint: modulo:atributo`) y el motor la importa. Quien escribe la plantilla elige
  qué se ejecuta.
- **Controles que desaparecen.** Un modelo puede olvidar un control, o quitarlo porque el
  texto que recibió se lo pedía. Un proyecto sin `gate:` publica sin compuerta.

Además, la forma de un pipeline tiene que poder auditarse y repetirse, y el modelo local
disponible es pequeño: no se puede confiar en que diseñe bien sin comprobaciones.

SPEC-043 ya dejó anotado que permitir **añadir** agentes que la plantilla no declara
requiere una decisión de arquitectura. Es esta.

## Decisión

**El modelo elige; la plataforma construye; una persona aprueba.**

1. **Catálogo cerrado y versionado en el repositorio.** Declara los arquetipos de agente,
   los equipos ya probados (el de papers: investigador, redactor, revisor, formateador y
   publicador) y los controles. Ampliarlo es cambiar código, por PR.
2. **El modelo no escribe la plantilla.** Produce un diseño estructurado: identificadores del
   catálogo, parámetros dentro de sus límites y texto (nombres e instrucciones). No puede
   fijar funciones, módulos, rutas, herramientas ni colecciones; un campo no previsto
   invalida el diseño. Un **compilador determinista** traduce el diseño a la plantilla que el
   motor ya entiende.
3. **Los mínimos los impone el compilador, no el prompt.** Todo proyecto generado lleva
   aprobación humana, traza por paso, RAG aislado, vueltas de revisión acotadas y ninguna
   salida a internet (salvo el descubrimiento de literatura con la compuerta científica).
4. **El riesgo se calcula con reglas** a partir de respuestas de la persona, y determina qué
   controles son obligatorios. La persona puede subirlo, no bajarlo.
5. **Nada existe sin aprobación humana.** En la v1 solo un `admin` genera y aprueba.
6. **Se genera al diseñar, nunca al ejecutar.** Una ejecución usa un proyecto fijo.
7. **Falla cerrada.** Un diseño inválido se reintenta una vez; si vuelve a fallar no hay
   proyecto. Un proyecto generado cuya plantilla no carga **no** cae en la de otro.
8. **Las plantillas generadas viven en base de datos**, ligadas a su proyecto, como fijó
   ADR-0005 para las plantillas de usuario.

## Alternativas consideradas

- **El modelo escribe el `template.yaml` y los perfiles directamente.** Es lo más flexible y
  lo menos código. Pero obliga a validar texto abierto para que no nombre funciones
  arbitrarias ni omita controles: una lista de prohibiciones que siempre va por detrás.
  Descartada.
- **Swarm: los agentes se crean durante la ejecución según haga falta.** Se adapta a casos
  imprevistos, pero cada ejecución tiene una forma distinta: no se puede auditar, repetir ni
  garantizar qué controles se aplicaron, y en una GPU de 8 GB no hay margen para agentes en
  paralelo. Descartada.
- **Un asistente con formulario, sin modelo.** Determinista y sin riesgo de inyección, pero
  pide a la persona que ya sepa qué agentes y controles necesita, que es lo que no sabe.
  Descartada como vía principal; la pantalla de revisión permite editar a mano la propuesta.
- **Más plantillas empaquetadas.** Revisadas y seguras, pero cada caso de uso nuevo sigue
  necesitando a una persona desarrolladora. Se mantienen: el generador no las sustituye.

## Consecuencias

- **Positivas:**
  - Crear un proyecto para un caso nuevo deja de requerir código.
  - La superficie de lo que un modelo puede hacer es la del catálogo, y se revisa en una PR.
  - Cada proyecto generado deja registrado qué se pidió, qué se propuso, qué se cambió y
    quién lo aprobó.
- **Negativas / coste:**
  - **El catálogo limita.** Un caso que necesite un agente o un control que no existe no se
    puede generar hasta que alguien lo programe.
  - **No garantiza que el harness sea suficiente.** Los controles de la v1 están pensados
    para documentos; un dominio como el legal o el clínico no tiene comprobaciones propias.
    La pantalla de revisión debe decir qué no se comprueba.
  - La plantilla de un proyecto deja de estar siempre en el repositorio: hay que resolverla
    por proyecto, versionarla y migrarla en base de datos.
  - Aprobar es responsabilidad de una persona que puede hacerlo sin leer.
- **Seguimiento:**
  - SPEC-045 desarrolla los criterios de aceptación.
  - Añadir exportación al repositorio, roles distintos de `admin` o herramientas con salida
    a internet exige revisar este ADR.
