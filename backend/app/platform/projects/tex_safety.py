"""Validacion de contenido TeX de plantillas (SPEC-039 / T27.4, AC5 y AC6).

Una plantilla de `output.templates` aporta un **preambulo** (y, a veces, ficheros `.sty`/`.cls`)
que el servidor **compila** (ADR-0014: `-no-shell-escape`, `openin_any=p`, `openout_any=p`). El
modelo de confianza esta en la bitacora de la tarea #571; en corto:

* El texto del **articulo** nunca llega aqui: se escapa entero (`paper_latex.escape_latex`).
* La plantilla es **dato del equipo** (se versiona en el repositorio, se revisa en PR), pero se
  valida igualmente **al cargar el proyecto**, porque es contenido ejecutable por TeX y el motor
  es la segunda linea de defensa, no la primera.

La validacion combina tres listas cerradas, y lo que no encaja se **rechaza** (falla cerrada):

1. **Primitivas prohibidas** (ver `_PROHIBIDO_SUBCADENAS`): escritura/lectura de ficheros, `\\write18`,
   `\\immediate`, `\\input`/`\\include` en cualquiera de sus formas, `\\catcode`, `\\csname`
   (permite construir una primitiva prohibida), `\\scantokens`, `\\special`, primitivas `pdf*`/`lua*`.
2. **Paquetes y clases**: solo los de TeX Live que instala la imagen del backend
   (`PAQUETES_PERMITIDOS`, `CLASES_PERMITIDAS`) mas los ficheros locales que la propia plantilla
   declara. `\\usepackage` con una forma que no se puede analizar (macros, varias lineas) se rechaza.
3. **Notacion `^^`** (permite codificar `\\write` sin escribirlo) y caracteres de control.

Es analisis lexico, no un interprete de TeX: no pretende demostrar que un preambulo es inocuo, sino
cerrar los caminos conocidos y obvios. Por eso las plantillas siguen siendo codigo revisado.
"""
from __future__ import annotations

import re
from typing import List, Tuple

MAX_BYTES = 32 * 1024

#: Clases de documento estandar de TeX Live (texlive-latex-base / -recommended / -extra).
CLASES_PERMITIDAS = frozenset({
    "article", "report", "book", "amsart", "scrartcl", "scrreprt", "scrbook", "IEEEtran", "elsarticle",
})

#: Paquetes de TeX Live que instala la imagen del backend. Ampliar la lista es un cambio de codigo
#: revisado a proposito: una plantilla nueva no puede traer un paquete que nadie haya mirado.
PAQUETES_PERMITIDOS = frozenset({
    "inputenc", "fontenc", "lmodern", "geometry", "graphicx", "booktabs", "adjustbox", "natbib",
    "hyperref", "amsmath", "amssymb", "amsfonts", "microtype", "setspace", "enumitem", "caption",
    "subcaption", "float", "multicol", "titlesec", "fancyhdr", "xcolor", "color", "tabularx", "array",
    "longtable", "url", "authblk", "parskip", "mathptmx", "helvet", "courier", "balance", "etoolbox",
    "ifthen", "textcomp",
})

#: Subcadenas (en minuscula) que no pueden aparecer en ningun nombre de comando.
_PROHIBIDO_SUBCADENAS: Tuple[str, ...] = (
    "write", "immediate", "input", "openin", "openout", "readline", "catcode", "csname",
    "scantokens", "shellescape", "directlua", "luaexec", "latelua", "includegraphics",
    "graphicspath", "verbatiminput", "lstinput", "bibliography", "iffileexists",
)
#: Nombres de comando exactos prohibidos (en minuscula).
_PROHIBIDO_EXACTOS = frozenset({
    "read", "include", "includeonly", "closein", "closeout", "special", "nocite", "usetikzlibrary",
    "import", "subfile", "externaldocument",
})
_PROHIBIDO_PREFIJOS: Tuple[str, ...] = ("pdf", "lua")

_COMANDO = re.compile(r"\\([A-Za-z@]+|.)", re.DOTALL)
_USEPACKAGE = re.compile(
    r"\\(usepackage|RequirePackage)\s*(?:\[([A-Za-z0-9=,._\- ]*)\])?\s*\{([A-Za-z0-9,_\- ]+)\}")
_DOCCLASS = re.compile(
    r"\\(documentclass|LoadClass)\s*(?:\[([A-Za-z0-9=,._\- ]*)\])?\s*\{([A-Za-z0-9_\-]+)\}")
_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


class TexRechazado(ValueError):
    """El contenido TeX contiene algo que una plantilla no puede contener."""


def _sin_comentarios(texto: str) -> str:
    """Quita los comentarios `% ...` (un `\\%` no abre comentario)."""
    salida: List[str] = []
    for linea in texto.split("\n"):
        i = 0
        while i < len(linea):
            if linea[i] == "\\":
                i += 2
                continue
            if linea[i] == "%":
                linea = linea[:i]
                break
            i += 1
        salida.append(linea)
    return "\n".join(salida)


def _prohibido(nombre: str) -> bool:
    bajo = nombre.lower()
    return (bajo in _PROHIBIDO_EXACTOS
            or any(bajo.startswith(p) for p in _PROHIBIDO_PREFIJOS)
            or any(s in bajo for s in _PROHIBIDO_SUBCADENAS))


def validar_tex(texto: str, donde: str, *, es_preambulo: bool,
                locales: frozenset = frozenset()) -> None:
    """Rechaza (`TexRechazado`) contenido que una plantilla no puede tener.

    `es_preambulo`: el fichero se inserta tal cual antes de `\\begin{document}`, asi que ademas
    exige `\\documentclass` primero, prohibe `\\begin`/`\\end` y los nombres con `@`.
    `locales`: nombres (sin extension) de los `.sty`/`.cls` que la propia plantilla aporta.
    """
    if len(texto.encode("utf-8")) > MAX_BYTES:
        raise TexRechazado(f"{donde}: supera {MAX_BYTES // 1024} KB")
    if _CTRL.search(texto):
        raise TexRechazado(f"{donde}: contiene caracteres de control")
    if "^^" in texto:
        raise TexRechazado(f"{donde}: la notacion '^^' no esta permitida (permite ocultar comandos)")
    limpio = _sin_comentarios(texto)

    for m in _COMANDO.finditer(limpio):
        nombre = m.group(1)
        if len(nombre) == 1 and not nombre.isalpha():
            continue  # simbolo de control (\\, \&, \{ ...): inocuo
        if _prohibido(nombre):
            raise TexRechazado(f"{donde}: el comando \\{nombre} no esta permitido en una plantilla")
        if es_preambulo and "@" in nombre:
            raise TexRechazado(f"{donde}: los comandos internos (\\{nombre}) no estan permitidos en el preambulo")
        if es_preambulo and nombre in ("begin", "end"):
            raise TexRechazado(f"{donde}: \\{nombre} no esta permitido en el preambulo")

    # \usepackage / \RequirePackage: cada aparicion debe poder analizarse y apuntar a un paquete conocido.
    usos = len(re.findall(r"\\(?:usepackage|RequirePackage)(?![A-Za-z@])", limpio))
    analizados = list(_USEPACKAGE.finditer(limpio))
    if usos != len(analizados):
        raise TexRechazado(f"{donde}: hay un \\usepackage que no se puede analizar "
                           "(use la forma \\usepackage[opciones]{paquete} en una linea)")
    for m in analizados:
        for paquete in (p.strip() for p in m.group(3).split(",")):
            if paquete not in PAQUETES_PERMITIDOS and paquete not in locales:
                raise TexRechazado(f"{donde}: el paquete '{paquete}' no esta en la lista permitida")

    usos = len(re.findall(r"\\(?:documentclass|LoadClass)(?![A-Za-z@])", limpio))
    clases = list(_DOCCLASS.finditer(limpio))
    if usos != len(clases):
        raise TexRechazado(f"{donde}: hay un \\documentclass que no se puede analizar")
    for m in clases:
        if m.group(3) not in CLASES_PERMITIDAS and m.group(3) not in locales:
            raise TexRechazado(f"{donde}: la clase '{m.group(3)}' no esta en la lista permitida")

    if es_preambulo:
        primero = limpio.strip()
        if not primero.startswith("\\documentclass"):
            raise TexRechazado(f"{donde}: debe empezar por \\documentclass")
        if len(clases) != 1:
            raise TexRechazado(f"{donde}: debe declarar exactamente un \\documentclass")
        if limpio.count("[__NATBIB__]{natbib}") != 1 or limpio.count("__NATBIB__") != 1:
            raise TexRechazado(
                f"{donde}: debe cargar natbib con exactamente \\usepackage[__NATBIB__]{{natbib}} "
                "(la plataforma sustituye __NATBIB__ segun el estilo de cita)")
