# Checklist de verificación manual de #708 (exportación LaTeX/PDF)

- **Para qué:** cerrar las comprobaciones que ningún test automático sustituye antes de activar `pdf` en `template.yaml`.
- **Guion detallado:** [recorrido-paper.md](recorrido-paper.md). Los números entre paréntesis remiten a él.
- **Resultado:** marca cada fila y anota lo que viste. Un ❌ que sea una comprobación pendiente va a #708; un defecto nuevo va a un issue con captura.

## A. Antes de empezar
- [ ] Rama aparte desde `develop` con `pdf` añadido a `output.formats` de `alejandria-magazine/template.yaml`. **No lo actives en `develop`** hasta cerrar B, C, D y E.
- [ ] `docker compose up --build` (frontend en :8080). Anota el LLM usado, la versión de TeX y el commit.
- [ ] Dos usuarios (autor y revisor), o `PUBLICATION_ALLOW_SELF_APPROVAL=true` con `DEBUG=true`.
- [ ] 3 a 5 PDFs abiertos de un tema que conozcas, y salida a Crossref/OpenAlex.

## B. Imagen y motor TeX (#708 §1, bloqueante)
- [ ] La imagen del backend **construye**; los nombres de paquete `texlive-*` eran una estimación.
- [ ] Mide el tamaño real (el ADR-0014 estima unos +300 MB). `pdflatex` y `bibtex` están en el `PATH`.
- [ ] La plantilla `generic` encuentra todos sus paquetes (`booktabs`, `natbib`, `adjustbox`…), y `draftwatermark` está instalado.
- [ ] La lista cerrada de `tex_safety.py` coincide con la imagen real: nada permitido sin instalar, nada necesario que falte.

## C. Sandbox (#708 §3, lo más importante)
Prueba con `.tex` hostiles; todos deben fallar sin leer ni ejecutar nada fuera del directorio de trabajo.
- [ ] `\input{/etc/passwd}` y `\openin` fuera del directorio.
- [ ] `\write18` e `\immediate\write18`.
- [ ] `\openout` fuera del directorio.
- [ ] Bucle infinito o salida enorme: el límite de tiempo mata todo el árbol de procesos y se borra el directorio temporal.
- [ ] Varias peticiones simultáneas a `paper.pdf`: máximo 2, el resto recibe 503 con `Retry-After`.
- [ ] El subproceso no hereda `SECRET_KEY`.
- [ ] Decide si endurecer la red del contenedor. «Sin red» es un supuesto del ADR-0014, no una garantía.
- [ ] Escapado de `\write18` y `\input` en el título de un artículo (7.1).

## D. Compilación real (#708 §2, §8, §9)
- [ ] Artículo con citas, tabla y figura. Compila el `.zip` tal cual: `pdflatex`, `bibtex`, `pdflatex`, `pdflatex` (6.2).
- [ ] Los **6 estilos** de cita (`apa`, `ieee`, `vancouver`, `chicago`, `nature`, `acl`) sin avisos ni referencias indefinidas.
- [ ] Una referencia no verificada sale como «[sin verificar]» en el PDF, y `\citeunv` compila sin errores nuevos.
- [ ] `bibtex` sobre el `.bib` filtrado: las claves `ref<n>` coinciden con las del `.tex`.
- [ ] Valida `paper.csl.json` con pandoc `--citeproc`.
- [ ] Figuras reales: aparecen en `figures/` y se ven en el PDF; una figura no referenciada no entra.
- [ ] Descarga el `.zip` dos veces: mismo sha256 y mismo `X-Export-Version`.
- [ ] Compila `two-column` en el zip y en `paper.pdf?template=two-column`.
- [ ] Mide tiempo y memoria de una compilación típica y de una grande, y ajusta los límites si hace falta.
- [ ] Sin motor TeX (local sin Docker): el botón avisa y el `.tex` sigue disponible.
- [ ] Compila el `.tex` fuera de la plataforma, por ejemplo en Overleaf.

## E. Borradores y compuerta (#708 §6)
- [ ] «BORRADOR» es visible y legible en cada página del PDF, sin tapar texto.
- [ ] Un artículo final sale limpio, sin marca y sin sufijo.
- [ ] `published` con compuerta bloqueante se trata como borrador. Es más estricto que `PUBLICATION_GATE_ENFORCE=false`; confirma que es lo que se quiere.
- [ ] Un publicado cuyo texto cambia pasa a borrador, y el mensaje lo explica.
- [ ] `?final=true` y `X-Export-Mode: final` en un artículo sin aprobar siguen dando 409 o borrador.
- [ ] Los nombres `-borrador` y `references-borrador` compilan juntos sin editar.
- [ ] Informe de compuerta obsoleto: cambia las fuentes sin reevaluar y el modo pasa a borrador.

## F. Interfaz en navegador (§9 del guion)
- [ ] Menú «Exportar»: abrir y cerrar con ratón y teclado, y foco correcto.
- [ ] **CORS:** con la API en otro origen, el fichero conserva su nombre y salen los avisos de figuras omitidas y de referencias no verificadas. El fix de #720 lo corrige, pero falta verlo en un navegador real.
- [ ] Selector de plantilla: `?template=` solo si no es la por defecto y solo en `.tex`, `.zip` y `.pdf`.
- [ ] Mensajes de error 409, 422, 403 y 404.
- [ ] es/en, tema claro y oscuro, y pantallas estrechas.
- [ ] Que alguien que no conoce el repo haga las fases 1 a 6 solo (8.3).

## G. Fuera del menú de exportación, pero abierto
- [ ] El `.docx` abre en Word y LibreOffice sin aviso de «dañado» (§10 de #708).
- [ ] Prueba con el modelo pequeño que borraba secciones: el texto sale íntegro y `formatter_report` lo refleja (§5).
- [ ] Migración 0015 en Postgres real, con `upgrade` y `downgrade` (§7).
- [ ] Pipeline completo de un proyecto paper con Ollama.

## Cambios posteriores al guion
- **#720** resuelve el punto de CORS de 9.13.
- **#721** (T27.6c, #713) hace que el paper use su propia plantilla. Verifica que **sus artículos ahora quedan en `in_review`** y necesitan aprobación humana (3.5, 5.4). Con eso, la nota «los endpoints leen la configuración de AlejandrIA» de «Fuera de alcance» ya no aplica.
- **Suite completa:** confirma en la CI de Linux que `test_no_tracked_databases` queda verde (en Windows falla con WinError 32).

## Al terminar
Si B, C, D y E pasan, abre una PR aparte que active `pdf` en `template.yaml`.
