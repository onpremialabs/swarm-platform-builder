# Guía de usuario: de las fuentes al PDF de un paper

Esta guía recorre el proyecto **Paper científico** de principio a fin. Genera manuscritos con
resumen, introducción, métodos, resultados, discusión y referencias (IMRaD). Los tipos «propuesta
de diseño» y «descripción de sistema» todavía no se pueden elegir al ejecutar.

## Antes de empezar

- La plataforma está [instalada](./installation) y con un modelo de lenguaje configurado.
- Ten claro el tema y reúne las fuentes. Hacen falta **al menos 3 fuentes citables** con texto
  suficiente; con menos, el Investigador se detiene y no escribe.
- Los modelos locales pequeños se equivocan: inventan datos o atribuyen a una fuente lo que no dice.
  Cuenta con leer y corregir el texto.

## 1. Entra al proyecto

En la selección de proyectos abre **Paper científico**, o crea uno propio de ese tipo.

## 2. Reúne las fuentes

En **Documentos** tienes dos caminos, que puedes combinar:

- **Subir a la biblioteca**: tus PDF o documentos.
- **Referencias bibliográficas → Buscar referencias**: escribe la consulta, pulsa **Buscar** y
  acepta en la pestaña **Candidatos** los que te sirvan. Solo se ofrecen referencias verificadas.
  Si una ficha queda «solo resumen», sube su PDF para dar más texto al Investigador. También puedes
  usar **Importar BibTeX / DOI**.

Para que el PDF final no quede bloqueado:

- Las referencias deben estar **verificadas** (con DOI que se resuelva).
- En este proyecto, un documento declarado **«Aportado por el autor»** (sin DOI) **bloquea** la
  versión final. Sirve para trabajar en borrador, no para publicar.
- **No subas tu propio borrador como fuente**: el artículo se citará a sí mismo.

## 3. Ejecuta el pipeline

1. Abre **Flow Designer** y el flujo completo: Investigador → Redactor → Revisor → Formateador →
   Publicador.
2. Pulsa **Ejecutar pipeline**.
3. Rellena **Título del artículo** y **Descripción / enfoque**. Di qué quieres demostrar, qué
   alcance tiene y qué no existe todavía. Es lo que más influye en el resultado.
4. En **Fuentes de información (RAG)** marca los documentos que debe usar.
5. En **Opciones avanzadas** puedes dar palabras clave y una estructura.
6. Pulsa **Ejecutar pipeline** y sigue el progreso en pantalla. Puede tardar varios minutos.

Si el Revisor considera que el texto no es coherente, el flujo **se pausa** y te pregunta si quieres
subir otra fuente o continuar.

Si el Investigador **se abstiene**, faltan fuentes verificadas o texto en ellas: vuelve al paso 2.

## 4. Revisa el texto

Abre el artículo en **Artículos**. Normalmente queda en estado **Pendiente** de aprobación.

- Lee el texto entero y contrasta cada cifra y cada cita con su fuente. La puntuación del Revisor no
  sustituye esta lectura.
- **Por qué este resultado**, debajo del texto, muestra qué fragmentos usó cada agente.
- Para corregir, pulsa **Editar** y guarda.

## 5. Declara el autor y pasa la compuerta

1. En el panel lateral pulsa **Declararme autor responsable**.
2. En **Compuerta de publicación** pulsa **Reevaluar**. Hazlo cada vez que cambies el texto.
3. Resuelve cada bloqueo. Los habituales:

| Bloqueo | Qué hacer |
|---|---|
| Referencia sin verificar o sin DOI | **Aportar DOI**, o quitar la cita y usar otra fuente |
| Documento aportado por el autor | Sustituirlo por una fuente con DOI |
| Marcadores sin rellenar (`TODO`, `[citation needed]`…) | Completar o borrar la frase |
| Falta una sección o está fuera de orden | Corregir los encabezados |

## 6. Aprueba

Con la compuerta sin bloqueos, pulsa **Aprobar artículo**. Aprueba un revisor asignado
(**Asignar revisor**, por email o nombre) o, en este proyecto, el propio administrador que lanzó el
pipeline. Si trabajas solo y no eres administrador, pide que asignen un revisor.

La aplicación permite aprobar aunque queden bloqueos, según su configuración, pero entonces **no
podrás descargar la versión final**.

Si el artículo aparece en **Revisión humana**, el flujo agotó sus vueltas de corrección: lee el
motivo, recházalo y vuelve a ejecutar.

## 7. Descarga

- **PDF**: pulsa **Vista previa** y, en la vista «PDF», **Descargar PDF**. Sale sin marca de agua
  cuando el artículo está aprobado y la compuerta pasó sobre ese mismo texto; si no, lleva
  «BORRADOR». Necesita el motor TeX instalado en el servidor.
- **LaTeX y bibliografía**: menú **Exportar** (`.zip`, `.tex`, `.bib`).

Los artículos publicados aparecen en la revista pública **AlejandrIA Magazine**.

## Problemas frecuentes

| Qué ves | Causa probable |
|---|---|
| «La búsqueda bibliográfica está desactivada» | La instalación no la tiene activada; importa BibTeX o DOI |
| El artículo cita tu propio borrador | Lo subiste como fuente: desmárcalo y vuelve a ejecutar |
| La sección Resultados presenta datos de otros como propios | No tienes resultados propios: acláralo en la descripción y corrige el texto |
| No aparece **Aprobar artículo** | No eres revisor de ese artículo, o no está en **Pendiente** |
| El PDF sale con «BORRADOR» | Falta aprobar, hay bloqueos o el texto cambió desde la última evaluación |
