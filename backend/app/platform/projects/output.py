"""Bloque `output:` de `template.yaml` (SPEC-044 / T32.5, AC12).

Declara en qué formatos se exporta el artículo del proyecto y con qué plantilla LaTeX:

    output:
      formats: [html, latex]   # html | latex | pdf | docx
      template: generic        # `generic` o un id del catalogo `templates`
      templates:               # catalogo opcional (SPEC-039 / T27.4, AC6)
        - id: two-column
          name: Dos columnas
          formats: [latex, pdf]            # solo los que usan plantilla; por defecto ambos
          preamble: export/two-column.tex  # bajo <proyecto>/export/
          files: [export/x.sty]            # opcional: .sty/.cls que viajan en el zip
          license: CC0-1.0
          source: Escrita para este proyecto
        - id: oficial-x
          name: Revista X
          official_url: https://...        # solo enlace: no se incluye ni se puede elegir

Se valida **al cargar el proyecto**: un valor roto es un `TemplateError`, no un fallo a la hora de
exportar. Mismo patrón que `planner:` (SPEC-043): clave desconocida, tipo erróneo o lista vacía se
rechazan con un mensaje que dice qué falla. `pdf` (T32.6, ADR-0014) es válido: declararlo ofrece la
descarga `.pdf` **si el despliegue tiene motor TeX**; sin motor, el proyecto carga igual y el PDF se
desactiva con aviso en tiempo de ejecución (no es un error de configuración).

Decisión de ubicación: vive junto al cargador (`platform/projects/`) y no en el paquete del
renderizador LaTeX (T32.4), para que validar la plantilla no dependa del renderizador y los dos
puedan evolucionar por separado. T32.7 lee `ProjectPackage.output`.

`docx` (SPEC-039/T27.3) es un formato propio, no derivado de `latex`: el .docx se genera sin LaTeX ni
motor TeX, asi que un proyecto puede ofrecerlo solo. (`zip` y CSL JSON si se derivan de `latex`.)

Sin bloque `output:` se conserva el comportamiento anterior: solo HTML.

**Catalogo de plantillas (T27.4, AC6).** `output.template` ya no es un unico valor fijo: los validos
son `generic` (incorporada, siempre disponible, salida identica a la de antes) y las plantillas
registradas en `output.templates`. Anadir una es declararla en `template.yaml` y dejar su fichero bajo
`<proyecto>/export/`; se valida **al cargar** (id, duplicados, formatos, rutas que no escapan de
`export/`, contenido TeX por `tex_safety`) y el contenido se **lee en ese momento**: lo que se
valido es exactamente lo que se compila. Una entrada con solo `official_url` enlaza a la oficial
(licencia dudosa o no redistribuible) sin incluirla. `docx` y `html` no usan plantilla.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Dict, Optional, Tuple

from app.platform.projects.tex_safety import MAX_BYTES, TexRechazado, validar_tex

FORMATOS_SOPORTADOS = ("html", "latex", "pdf", "docx")
FORMATOS_RESERVADOS: Tuple[str, ...] = ()   # ninguno desde T32.6
PLANTILLAS_SOPORTADAS = ("generic",)   # incorporadas; el resto sale del catalogo `templates`
CLAVES_SOPORTADAS = ("formats", "template", "templates")
DEFAULT_FORMATS: Tuple[str, ...] = ("html",)
DEFAULT_TEMPLATE = "generic"


FORMATOS_CON_PLANTILLA = ("latex", "pdf")   # los que se derivan del .tex; docx y html no usan plantilla
CLAVES_PLANTILLA = ("id", "name", "formats", "preamble", "files", "license", "source", "official_url")
_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
_NOMBRE_FICHERO = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}\.(?:sty|cls)$")
_URL_OFICIAL = re.compile(r"^https://[A-Za-z0-9.-]+(?::\d+)?(?:/[A-Za-z0-9._~:/?#@!$&'()*+,;=%-]*)?$")
MAX_FICHEROS = 8
MAX_PLANTILLAS = 20


class OutputConfigError(ValueError):
    """El bloque `output:` no es utilizable. El mensaje dice por qué."""


@dataclass(frozen=True)
class TemplateEntry:
    """Una plantilla del catalogo (`output.templates`) o la incorporada `generic`.

    `preamble is None` en dos casos: la incorporada (`builtin`) y una entrada solo-enlace
    (`official_url`), que se lista pero **no se puede elegir** (`selectable` es falso).
    El contenido se lee y valida al cargar el proyecto; aqui ya viaja como texto/bytes.
    """

    id: str
    name: str
    formats: Tuple[str, ...] = FORMATOS_CON_PLANTILLA
    license: str = ""
    source: str = ""
    official_url: str = ""
    preamble: Optional[str] = None
    files: Tuple[Tuple[str, bytes], ...] = ()   # (nombre en la raiz del zip, bytes), orden fijo
    builtin: bool = False

    @property
    def selectable(self) -> bool:
        return self.builtin or self.preamble is not None

    @property
    def identity(self) -> str:
        """Identidad para el hash de version: el id; y, si trae contenido propio, tambien su sha256.

        `generic` queda como `"generic"` (el hash de T27.1 no cambia); un cambio en el preambulo o en
        un fichero de una plantilla cambia el hash aunque el id sea el mismo."""
        if self.builtin or self.preamble is None:
            return self.id
        h = hashlib.sha256(self.preamble.encode("utf-8"))
        for nombre, datos in self.files:
            h.update(b"\0" + nombre.encode("utf-8") + b"\0" + datos)
        return f"{self.id}@{h.hexdigest()[:16]}"


GENERIC = TemplateEntry(id="generic", name="Generic (article)", license="Apache-2.0",
                        source="swarm-platform-builder", builtin=True)


@dataclass(frozen=True)
class OutputConfig:
    formats: Tuple[str, ...] = DEFAULT_FORMATS
    template: str = DEFAULT_TEMPLATE
    #: catalogo declarado en `output.templates` (puede incluir entradas solo-enlace); `generic` no esta.
    templates: Tuple[TemplateEntry, ...] = ()

    def available(self) -> Tuple[TemplateEntry, ...]:
        """Plantillas que se pueden elegir: `generic` primero y las del catalogo con contenido."""
        return (GENERIC,) + tuple(t for t in self.templates if t.selectable)

    def get(self, template_id: str) -> Optional[TemplateEntry]:
        """La plantilla elegible con ese id, o `None`. Solo compara contra el catalogo cargado."""
        return next((t for t in self.available() if t.id == template_id), None)

    @property
    def default(self) -> TemplateEntry:
        return self.get(self.template) or GENERIC


def _formatos(crudo: Any) -> Tuple[str, ...]:
    if crudo is None:
        return DEFAULT_FORMATS
    if not isinstance(crudo, list):
        raise OutputConfigError("'output.formats' debe ser una lista de formatos")
    if not crudo:
        raise OutputConfigError(
            f"'output.formats' no puede estar vacía (soportados: {', '.join(FORMATOS_SOPORTADOS)})")
    vistos: list = []
    for formato in crudo:
        if not isinstance(formato, str):
            raise OutputConfigError(f"'output.formats' solo admite textos, no {formato!r}")
        nombre = formato.strip().lower()
        if nombre in FORMATOS_RESERVADOS:
            raise OutputConfigError(
                f"'output.formats': '{nombre}' aún no está disponible (llegará en una segunda "
                f"entrega); por ahora solo {', '.join(FORMATOS_SOPORTADOS)}")
        if nombre not in FORMATOS_SOPORTADOS:
            raise OutputConfigError(
                f"'output.formats': formato desconocido '{formato}' "
                f"(soportados: {', '.join(FORMATOS_SOPORTADOS)})")
        if nombre not in vistos:
            vistos.append(nombre)
    return tuple(vistos)




def _ruta_segura(raiz: Optional[Path], crudo: Any, donde: str, extensiones: Tuple[str, ...]) -> Path:
    """Ruta de un fichero de plantilla, garantizada bajo `<raiz>/export/` (sin `..`, sin absolutas,
    sin symlinks que salgan). Nunca relativa al directorio de trabajo."""
    if raiz is None:
        raise OutputConfigError(f"{donde}: no se puede resolver la ruta sin el directorio del proyecto")
    if not isinstance(crudo, str) or not crudo.strip():
        raise OutputConfigError(f"{donde}: la ruta debe ser un texto no vacio")
    if "\\" in crudo or "\x00" in crudo or ":" in crudo or crudo.startswith("/"):
        raise OutputConfigError(f"{donde}: ruta no permitida '{crudo}' (use una ruta relativa 'export/<fichero>')")
    partes = PurePosixPath(crudo).parts
    if len(partes) < 2 or partes[0] != "export" or any(p in ("", ".", "..") for p in partes):
        raise OutputConfigError(f"{donde}: la ruta '{crudo}' debe ser 'export/<fichero>' dentro del proyecto")
    base = (raiz / "export").resolve()
    destino = (raiz / Path(*partes)).resolve()
    if base not in destino.parents:
        raise OutputConfigError(f"{donde}: la ruta '{crudo}' apunta fuera de export/ del proyecto")
    if destino.suffix not in extensiones:
        raise OutputConfigError(f"{donde}: '{crudo}' debe terminar en {' o '.join(extensiones)}")
    if not destino.is_file():
        raise OutputConfigError(f"{donde}: el fichero '{crudo}' no existe en {base}")
    if destino.stat().st_size > MAX_BYTES:
        raise OutputConfigError(f"{donde}: '{crudo}' supera {MAX_BYTES // 1024} KB")
    return destino


def _texto(entrada: Dict[str, Any], clave: str, donde: str, *, obligatorio: bool) -> str:
    valor = entrada.get(clave)
    if valor is None:
        if obligatorio:
            raise OutputConfigError(f"{donde}: falta '{clave}'")
        return ""
    if (not isinstance(valor, str) or not valor.strip() or len(valor) > 200
            or any(c in valor for c in "\r\n\x00")):
        raise OutputConfigError(f"{donde}: '{clave}' debe ser un texto de una linea (maximo 200 caracteres)")
    return valor.strip()


def _formatos_plantilla(crudo: Any, donde: str) -> Tuple[str, ...]:
    if crudo is None:
        return FORMATOS_CON_PLANTILLA
    if not isinstance(crudo, list) or not crudo:
        raise OutputConfigError(f"{donde}: 'formats' debe ser una lista no vacia")
    vistos: list = []
    for f in crudo:
        f = f.strip().lower() if isinstance(f, str) else f
        if f not in FORMATOS_CON_PLANTILLA:
            raise OutputConfigError(
                f"{donde}: formato '{f}' no soportado por una plantilla "
                f"(solo {', '.join(FORMATOS_CON_PLANTILLA)}; docx y html no usan plantilla)")
        if f not in vistos:
            vistos.append(f)
    return tuple(vistos)


def _entrada_plantilla(crudo: Any, indice: int, raiz: Optional[Path]) -> TemplateEntry:
    if not isinstance(crudo, dict):
        raise OutputConfigError(f"'output.templates' #{indice + 1}: cada plantilla debe ser un mapa")
    ident = crudo.get("id")
    donde = f"'output.templates' '{ident}'" if isinstance(ident, str) else f"'output.templates' #{indice + 1}"
    desconocidas = sorted(set(crudo) - set(CLAVES_PLANTILLA), key=str)
    if desconocidas:
        raise OutputConfigError(f"{donde}: claves que no se reconocen: {', '.join(map(str, desconocidas))} "
                                f"(soportadas: {', '.join(CLAVES_PLANTILLA)})")
    if not isinstance(ident, str) or not _ID.match(ident):
        raise OutputConfigError(f"{donde}: 'id' debe ser minusculas, digitos y guiones (maximo 40)")
    if ident in PLANTILLAS_SOPORTADAS:
        raise OutputConfigError(f"{donde}: '{ident}' es una plantilla incorporada y no se puede redefinir")
    nombre = _texto(crudo, "name", donde, obligatorio=True)
    licencia = _texto(crudo, "license", donde, obligatorio=False)
    procedencia = _texto(crudo, "source", donde, obligatorio=False)
    url = _texto(crudo, "official_url", donde, obligatorio=False)
    if url and not _URL_OFICIAL.match(url):
        raise OutputConfigError(f"{donde}: 'official_url' debe ser una URL https valida")
    formatos = _formatos_plantilla(crudo.get("formats"), donde)

    if crudo.get("preamble") is None:
        # Solo-enlace: no se incluye nada, asi que no hay nada que compilar ni que elegir.
        if not url:
            raise OutputConfigError(
                f"{donde}: declare 'preamble' (plantilla propia) o 'official_url' (enlace a la oficial)")
        if crudo.get("files"):
            raise OutputConfigError(f"{donde}: 'files' requiere 'preamble'")
        return TemplateEntry(id=ident, name=nombre, formats=formatos, license=licencia,
                             source=procedencia, official_url=url)

    if not licencia or not procedencia:
        raise OutputConfigError(f"{donde}: una plantilla incluida debe declarar 'license' y 'source' (procedencia)")

    crudos_files = crudo.get("files") or []
    if not isinstance(crudos_files, list) or len(crudos_files) > MAX_FICHEROS:
        raise OutputConfigError(f"{donde}: 'files' debe ser una lista de hasta {MAX_FICHEROS} rutas")
    ficheros: Dict[str, bytes] = {}
    for ruta_cruda in crudos_files:
        ruta = _ruta_segura(raiz, ruta_cruda, f"{donde} files", (".sty", ".cls"))
        if not _NOMBRE_FICHERO.match(ruta.name):
            raise OutputConfigError(f"{donde}: nombre de fichero no permitido '{ruta.name}'")
        if ruta.name in ficheros:
            raise OutputConfigError(f"{donde}: fichero repetido '{ruta.name}'")
        ficheros[ruta.name] = ruta.read_bytes()
    locales = frozenset(Path(n).stem for n in ficheros)
    ruta_pre = _ruta_segura(raiz, crudo.get("preamble"), f"{donde} preamble", (".tex",))
    try:
        preambulo = ruta_pre.read_bytes().decode("utf-8")
        for nombre_f, datos in sorted(ficheros.items()):
            validar_tex(datos.decode("utf-8"), f"{donde} fichero '{nombre_f}'",
                        es_preambulo=False, locales=locales)
        validar_tex(preambulo, f"{donde} preamble '{crudo['preamble']}'", es_preambulo=True, locales=locales)
    except UnicodeDecodeError:
        raise OutputConfigError(f"{donde}: los ficheros de plantilla deben ser UTF-8") from None
    except TexRechazado as error:
        raise OutputConfigError(str(error)) from None
    return TemplateEntry(id=ident, name=nombre, formats=formatos, license=licencia, source=procedencia,
                         official_url=url, preamble=preambulo.replace("\r\n", "\n").rstrip("\n") + "\n",
                         files=tuple(sorted(ficheros.items())))


def _catalogo(crudo: Any, raiz: Optional[Path]) -> Tuple[TemplateEntry, ...]:
    if crudo is None:
        return ()
    if not isinstance(crudo, list):
        raise OutputConfigError("'output.templates' debe ser una lista de plantillas")
    if len(crudo) > MAX_PLANTILLAS:
        raise OutputConfigError(f"'output.templates' admite como maximo {MAX_PLANTILLAS} plantillas")
    entradas = [_entrada_plantilla(c, i, raiz) for i, c in enumerate(crudo)]
    vistos: set = set()
    for e in entradas:
        if e.id in vistos:
            raise OutputConfigError(f"'output.templates': el id '{e.id}' esta duplicado")
        vistos.add(e.id)
    return tuple(entradas)


def _plantilla(crudo: Any, catalogo: Tuple[TemplateEntry, ...], formatos: Tuple[str, ...]) -> str:
    if crudo is None:
        return DEFAULT_TEMPLATE
    if not isinstance(crudo, str):
        raise OutputConfigError(f"'output.template' debe ser un texto, no {crudo!r}")
    elegibles = {t.id: t for t in (GENERIC,) + catalogo if t.selectable}
    if crudo not in elegibles:
        solo_enlace = next((t for t in catalogo if t.id == crudo), None)
        if solo_enlace is not None:
            raise OutputConfigError(
                f"'output.template': '{crudo}' es solo un enlace a la plantilla oficial "
                f"({solo_enlace.official_url}); no se incluye y no se puede usar")
        raise OutputConfigError(
            f"'output.template': plantilla desconocida '{crudo}' "
            f"(registradas: {', '.join(elegibles)})")
    faltan = [f for f in formatos if f in FORMATOS_CON_PLANTILLA and f not in elegibles[crudo].formats]
    if faltan:
        raise OutputConfigError(
            f"'output.template': la plantilla '{crudo}' no soporta el formato {', '.join(faltan)} "
            f"que declara 'output.formats' (soporta: {', '.join(elegibles[crudo].formats)})")
    return crudo


def parse_output(crudo: Any, raiz: Optional[Path] = None) -> OutputConfig:
    """Valida el bloque `output:`. `None` o ausente -> solo HTML, plantilla `generic`.

    `raiz` es el directorio del proyecto: sin el, un catalogo con ficheros no se puede resolver."""
    if crudo is None:
        return OutputConfig()
    if not isinstance(crudo, dict):
        raise OutputConfigError("'output' debe ser un mapa")
    desconocidas = sorted(set(crudo) - set(CLAVES_SOPORTADAS), key=str)
    if desconocidas:
        raise OutputConfigError(
            f"'output' tiene claves que no se reconocen: {', '.join(map(str, desconocidas))} "
            f"(soportadas: {', '.join(CLAVES_SOPORTADAS)})")
    formatos = _formatos(crudo.get("formats"))
    catalogo = _catalogo(crudo.get("templates"), raiz)
    return OutputConfig(
        formats=formatos,
        template=_plantilla(crudo.get("template"), catalogo, formatos),
        templates=catalogo,
    )
