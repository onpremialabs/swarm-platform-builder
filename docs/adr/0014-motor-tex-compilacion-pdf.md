# ADR-0014: Motor TeX para compilar el artículo a PDF: TeX Live en la imagen del backend, como subproceso

- **Estado:** Aceptado
- **Fecha:** 2026-12-01
- **Decisores:** Persona mantenedora (decisión Q2 de SPEC-044)
- **Specs relacionadas:** [SPEC-044](../specs/SPEC-044-latex-export-lossless-formatter.md) (T32.6, AC13)
- **Origen:** SPEC-044 §9 Q2 pedía elegir motor y lugar de ejecución y avisaba de que cualquiera
  de las dos opciones exige un ADR.

## Contexto

La exportación a LaTeX (T32.4, T32.7) entrega `.tex` y `.bib` que la persona compila por su cuenta.
AC13 añade un PDF opcional generado por la plataforma. Compilar significa **ejecutar un motor con
capacidad de leer y escribir ficheros y, mal configurado, lanzar procesos** sobre un documento cuyo
contenido viene de personas y de un modelo. El renderizador ya escapa todo el texto (AC10), pero
eso es una defensa; el motor necesita la suya.

## Decisión

1. **Motor: TeX Live (`pdflatex` + `bibtex`) instalado en la imagen Docker del backend**
   (`backend/Dockerfile`, paquetes `texlive-latex-base`, `-recommended`, `-extra` y
   `texlive-fonts-recommended`), **ejecutado como subproceso** del proceso del backend.
2. **Módulo sin LLM** `backend/app/platform/latex_compile.py`. Cadena `pdflatex → bibtex →
   pdflatex ×2` sobre los ficheros que genera `build_latex_export` (`paper.tex`, `references.bib`,
   `figures/*`), en un directorio temporal propio que se borra siempre. `bibtex` se omite si el
   documento no tiene citas.
3. **El PDF es opcional por proyecto** (`output.formats` con `pdf`) y **por despliegue**: sin motor
   (p. ej. desarrollo local sin Docker) `pdf` se desactiva con aviso; `.tex` y `.bib` no cambian.
4. **Bajo demanda y sin almacenar** (`GET /articles/{id}/paper.pdf`): sin tabla ni retención nueva.
5. **No se activa por defecto** en `alejandria-magazine`: la compilación real no se ha verificado
   aún con un artículo real en la imagen; cada despliegue lo declara tras comprobarlo.

## Modelo de amenaza

Se compila contenido que no controlamos: texto de personas, texto de un modelo y nombres de ficheros
de figuras. Amenazas y medidas:

| Amenaza | Medida |
|---|---|
| Ejecución de comandos (`\write18`, `\immediate\write18`) | `-no-shell-escape` y `shell_escape=f`; lista de argumentos, `shell=False`; el contenido nunca llega a una línea de comandos |
| Leer ficheros del servidor (`\input{/etc/passwd}`, `\openin`) | `openin_any=p`, `openout_any=p` (paranoico: solo rutas relativas bajo el directorio de trabajo, sin `..`), además del escapado de AC10 |
| Escribir fuera del directorio | `openout_any=p`; directorio temporal propio (`mkdtemp`, 0700) borrado en `finally` |
| Filtrar secretos del backend | Entorno limpio: solo `PATH` y variables de TeX; no se hereda `os.environ` |
| Bucle infinito o consumo de CPU | Tiempo máximo de toda la cadena; al agotarse se mata **todo el árbol** (grupo de sesión en POSIX, `taskkill /T` en Windows) |
| Salida o disco sin límite | Tope de tamaño del directorio (vigilado durante la ejecución) y del PDF |
| Ráfaga de peticiones | Máximo 2 compilaciones simultáneas; el resto espera unos segundos y se rechaza con 503 |
| Fuga de rutas o contenido en el error | El motivo es un resumen del log con solo las líneas `!` y las rutas sustituidas; nunca el contexto `l.N` (que cita el texto) |
| Nombres de figura hostiles | Lista blanca `[A-Za-z0-9._-]`; el resto se omite |
| Primera línea `%&formato` | `-no-parse-first-line` |

**Sin red es un supuesto, no una garantía.** TeX no abre sockets y la cadena no usa `\write18`, así
que no hay camino de red en el motor. Pero el subproceso hereda la red del contenedor: el
aislamiento de red real, si se exige, es del despliegue (red interna sin salida, política de red).
Tampoco hay `rlimit` de memoria ni usuario distinto del `app` del contenedor; los límites de
memoria/CPU del contenedor son la defensa de último recurso. Es un **sandbox de proceso, no de
kernel**: reduce la superficie, no la elimina.

## Alternativas descartadas

- **Contenedor aparte con el motor.** Aísla mejor (red, memoria, sistema de ficheros), pero exige
  un servicio más, una API interna entre backend y compilador, su despliegue, healthcheck y
  versionado, y mover ficheros entre ambos. Es desproporcionado para una descarga opcional y
  bajo demanda. Se reabrirá si se necesita aislamiento de red o de recursos garantizado.
- **`tectonic`.** Binario único y ligero, pero descarga paquetes de LaTeX **de la red** en la
  primera ejecución (lo contrario de «sin red»), su cadena con `natbib`/`bibtex` es menos probada
  con esta plantilla y añade una dependencia fuera de los repositorios de la distribución base.

## Consecuencias

- La imagen del backend crece del orden de **300 MB** y la superficie de seguridad aumenta (un
  motor más en la imagen). Se acepta porque el PDF es opcional y desactivable por proyecto.
- En local sin Docker no hay motor: `/exports` no ofrece `pdf` y `paper.pdf` responde 503 con el
  motivo. Nada más cambia.
- Un fallo de compilación no afecta a `.tex`/`.bib` y **no** marca el PDF como generado (no existe
  tal marca: no se almacena nada).
- Debe verificarse **a mano** en la imagen construida: compilar un artículo real y comprobar que
  los paquetes de la plantilla están. Este ADR y el código se escribieron sin motor TeX disponible.
