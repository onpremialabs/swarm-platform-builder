# Recorrido real: de la idea al PDF (guion de verificación manual)

- **Para qué:** comprobar de punta a punta que una persona puede construir un paper con la plataforma. Lo que los tests no pueden probar: la interfaz en un navegador, un LLM real, TeX Live y los ficheros descargados abiertos con herramientas de verdad.
- **Cubre:** SPEC-039, SPEC-043 y SPEC-044, y las comprobaciones pendientes de la issue #708 (secciones 1 a 3 y 6 a 9).
- **Tiempo estimado:** 2 a 3 horas con un LLM disponible y TeX Live o Docker.
- **Resultado:** apunta en cada fila ✅ / ❌ y qué viste. Un ❌ que sea una comprobación pendiente va a #708; un defecto nuevo va a un issue con captura.

## 0. Preparación

```bash
# Opción A — Docker (incluye TeX Live en la imagen del backend, ADR-0014); frontend en :8080
docker compose up --build

# Opción B — local (Windows): Qdrant + backend :8000 + frontend :5173
dev-local.cmd
```

- **TeX local (opción B):** necesitas `pdflatex` y `bibtex` en el PATH (MiKTeX o TeX Live). Sin ellos, compila el `.zip` en la imagen Docker.
- **Usuarios:** quien lanza el pipeline no puede aprobar su propio artículo. Usa dos usuarios (autor y revisor) o, solo en desarrollo, `PUBLICATION_ALLOW_SELF_APPROVAL=true` con `DEBUG=true`.
- **Un LLM real** (`LLM_PROVIDER`). Anota cuál usas: la calidad del manuscrito depende de él. Para las referencias hace falta salida a Crossref/OpenAlex.
- **Material:** 3 a 5 PDFs de papers abiertos sobre un tema que conozcas, para poder juzgar el resultado.
- **PDF en el servidor:** `pdf` no está activado en ningún `template.yaml` (hoy `output.formats: [html, latex]`). Para probarlo, añade `pdf` a `output.formats` del proyecto **en una rama aparte**. No lo actives por defecto hasta cerrar las secciones 1 a 3 de #708.

## 1. Crear el proyecto

| # | Paso | Debe ocurrir | Resultado |
|---|------|--------------|-----------|
| 1.1 | Crear un proyecto y elegir «Paper científico» | La opción aparece, en es y en en | |
| 1.2 | Abrir el proyecto | Se crean 5 agentes: investigador, redactor, revisor, formateador, publicador | |
| 1.3 | Abrir el Flow Designer | Abre con el flujo precargado (5 nodos, 4 aristas), no vacío | |
| 1.4 | Abrir los perfiles de agente | El texto es el del paper (IMRaD), no el de la revista | |
| 1.5 | Mirar redactor y revisor | Llevan el bloque «Guías de reporte» (CONSORT, PRISMA, STROBE) | |

## 2. Cargar fuentes

| # | Paso | Debe ocurrir | Resultado |
|---|------|--------------|-----------|
| 2.1 | Subir los PDFs a la biblioteca | Se indexan sin error | |
| 2.2 | Buscar literatura y añadir una fuente con DOI | La fuente entra en la biblioteca | |
| 2.3 | Crear un segundo proyecto y mirar su biblioteca | No ve las fuentes del primero | |

## 3. Planificar y generar

| # | Paso | Debe ocurrir | Resultado |
|---|------|--------------|-----------|
| 3.1 | Pedir el plan de redacción | Propone secciones y avisa si faltan fuentes | |
| 3.2 | Lanzar la ejecución | El streaming avanza agente a agente. Anota el tiempo de cada uno | |
| 3.3 | Abrir «Por qué este resultado» | Muestra modelo, fuentes recuperadas y decisión del revisor | |
| 3.4 | Si el revisor pide vueltas | El bucle se detiene como máximo a las 3 | |
| 3.5 | En la pausa humana, aprobar una vez y rechazar otra | Ambas decisiones continúan o detienen el pipeline como toca | |

## 4. Calidad del manuscrito

| # | Paso | Debe ocurrir | Resultado |
|---|------|--------------|-----------|
| 4.1 | Leer el texto entero | Estructura IMRaD completa, sin secciones vacías ni truncadas | |
| 4.2 | Comparar borrador y texto final | El Formateador no perdió ningún párrafo. Mira `formatter_report` en la traza | |
| 4.3 | Repetir con un modelo pequeño | Sigue sin perder texto; mira sobre todo la Discusión | |
| 4.4 | Revisar citas y referencias | Cada cita tiene su referencia y el número o el autor-año coincide con la lista | |
| 4.5 | Abrir el informe de la compuerta | Se ve qué referencias están verificadas y cuáles no | |

## 5. Borrador frente a final (SPEC-039 AC4)

| # | Paso | Debe ocurrir | Resultado |
|---|------|--------------|-----------|
| 5.1 | Con el artículo sin aprobar, abrir el menú «Exportar» | Acciones «Descargar borrador (…)» y aviso con los motivos | |
| 5.2 | Pedir `paper.tex` sin `?draft=true` | 409 | |
| 5.3 | Descargar el borrador | Sufijo `-borrador`; el `.bib` es `references-borrador`; con PDF, marca de agua legible en cada página | |
| 5.4 | Aprobar y publicar con la compuerta limpia | El modo pasa a final sin recargar a mano; ficheros sin sufijo ni marca | |
| 5.5 | Publicar con la compuerta bloqueante (provócalo con una referencia inexistente) | Sigue tratándose como borrador | |
| 5.6 | Cambiar el texto de un artículo publicado | Pasa a borrador hasta reevaluar, y el mensaje lo explica | |
| 5.7 | Probar `?final=true` y la cabecera `X-Export-Mode: final` en un artículo sin aprobar | Siguen dando 409 o borrador | |

## 6. Compilar de verdad

| # | Paso | Debe ocurrir | Resultado |
|---|------|--------------|-----------|
| 6.1 | Descargar el `.zip` y abrirlo con `unzip` y con el explorador | `main.tex`, la `.bib`, `MANIFEST.json` y `figures/` si las hay | |
| 6.2 | Compilar sin editar nada: `pdflatex main`, `bibtex main`, `pdflatex main`, `pdflatex main` | Sin errores; todas las citas resueltas | |
| 6.3 | Mirar las referencias no verificadas | Salen como «[sin verificar]» y constan en `omitted_references` del manifiesto | |
| 6.4 | Con figuras reales | Aparecen en `figures/` y se ven en el PDF; una figura no referenciada no entra | |
| 6.5 | Con `pdf` activado, descargar `paper.pdf` | Compila en el servidor y coincide con el tuyo | |
| 6.6 | Descargar el `.zip` dos veces | Mismo sha256 y misma cabecera `X-Export-Version` | |
| 6.7 | Validar `paper.csl.json` (pandoc `--citeproc` o el esquema CSL) | Válido; el `id` coincide con la clave BibTeX | |
| 6.8 | Abrir el `.docx` en Word (cuando esté #570) | Títulos, citas, referencias y marca de borrador correctos | |

## 7. Abuso y límites

| # | Paso | Debe ocurrir | Resultado |
|---|------|--------------|-----------|
| 7.1 | Poner en el título `\input{/etc/passwd}` y `\write18` | Sale escapado; el PDF no ejecuta nada ni lee ficheros | |
| 7.2 | Descargar con un usuario que no es dueño del artículo | 403 o 404 | |
| 7.3 | Lanzar varias compilaciones de PDF a la vez | Máximo 2 simultáneas; las demás esperan; hay tiempo límite | |

## 8. Interfaz

| # | Paso | Debe ocurrir | Resultado |
|---|------|--------------|-----------|
| 8.1 | Repetir las fases 1 y 5 en es y en en | Sin textos sin traducir ni claves a la vista | |
| 8.2 | Probar en tema claro y oscuro | Todo legible | |
| 8.3 | Que una persona que no conoce el repo haga las fases 1 a 6 sola | Lo completa sin ayuda ni tocar ficheros | |

## Criterio de «listo para otra persona»

- Las fases 1 a 6 pasan sin tocar código ni ficheros a mano.
- El PDF compila tal cual se descarga.
- El texto no pierde contenido y las referencias coinciden con las citas.
- Una persona que no conoce el repositorio completa el recorrido solo con la pantalla (8.3).

## Qué anotar

Tiempos, fallos, textos confusos y todo lo que esperabas y no apareció. Registra además el modelo usado, la versión de TeX y el commit probado.

## 9. Menú «Exportar» (SPEC-039 T27.7; pendiente de comprobar en navegador)

| # | Paso | Debe ocurrir | Resultado |
|---|------|--------------|-----------|
| 9.1 | En el detalle del artículo, abrir «Exportar» con ratón y con teclado (Enter/Espacio, flechas, Esc) | Se abre un panel; el foco entra en él; Esc y clic fuera lo cierran y el foco vuelve al botón; Tab fuera lo cierra | |
| 9.2 | Comprobar que ya no existe la tarjeta «Descargas» | Solo hay un punto de exportación | |
| 9.3 | Proyecto con `latex`, `docx` y `pdf` declarados | Ofrece .zip, .tex, .bib, CSL JSON, .docx y (si hay motor TeX) PDF; sin motor, nota de PDF no disponible | |
| 9.4 | Proyecto sin exportaciones, o artículo sin texto | Botón deshabilitado con la explicación a la vista | |
| 9.5 | `paper-cientifico`: elegir `two-column` y descargar `.zip`, `.tex` y `.pdf` | La petición lleva `?template=two-column`; con `generic` (por defecto) no lleva `template`; `.bib`/CSL/.docx nunca lo llevan | |
| 9.6 | Con una plantilla que no admite `pdf` | La acción PDF aparece deshabilitada y lo explica | |
| 9.7 | Entradas de plantillas oficiales (solo-enlace) | Son enlaces `https` que abren en pestaña nueva; no se pueden seleccionar | |
| 9.8 | Descargar el `.docx` de un artículo con figuras | Descarga y aviso no bloqueante «se omitieron N figuras» | |
| 9.9 | Descargar un artículo con referencias sin verificar | Aviso «se omitieron N referencia(s) no verificada(s)» | |
| 9.10 | Aprobar y publicar con el menú cargado | El modo pasa a final sin recargar la página | |
| 9.11 | Provocar 409 (cambiar el estado en otra pestaña), 422 de plantilla y 403/404 | Mensaje traducido, sin texto del servidor sin escapar; el menú se actualiza tras 409/422 | |
| 9.12 | Repetir 9.1 a 9.11 en es/en y en tema claro/oscuro | Sin claves a la vista; todo legible; el panel no se corta en pantallas estrechas | |
| 9.13 | Si el frontend se sirve desde otro origen que el API (`VITE_API_URL`) | Los avisos 9.8/9.9 aparecen y el fichero conserva su nombre (`Content-Disposition`): el backend expone esas cabeceras por CORS (`expose_headers`). Sin eso el nombre caería a `articulo.<ext>` | |

