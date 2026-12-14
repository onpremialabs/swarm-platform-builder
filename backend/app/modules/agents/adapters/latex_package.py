"""Paquete `.zip` reproducible del manuscrito (SPEC-039 / AC1 y AC3, T27.1).

Empaqueta lo que ya produce el exportador LaTeX de SPEC-044 (`build_latex_export`): no
genera LaTeX por su cuenta. Contenido, en este orden fijo:

    main.tex                 el manuscrito (preambulo = plantilla `generic`)
    <bib_name>.bib           references.bib (references-borrador.bib en un borrador, porque el
                             .tex dice \\bibliography{references-borrador} y asi compila tal cual)
    MANIFEST.json            version (sha256 del texto fuente), plantilla, modo, sha256 por fichero
    <bib_name>.csl.json      la misma biblioteca verificada en CSL JSON (T27.2)
    figures/<nombre>         solo las figuras que el .tex referencia
    <fichero>.sty/.cls       solo si la plantilla elegida del catalogo (T27.4) los aporta, en orden
                             alfabetico y tras las figuras; `generic` no anade ninguno

Determinismo (AC3): mismo contenido, mismos bytes. Orden de entradas fijo (las figuras por
nombre), `date_time` fijo (1980-01-01), permisos y sistema creador fijos, compresion DEFLATE
nivel 9 y JSON del manifiesto canonico (claves ordenadas, sin fechas ni identificadores de
ejecucion). Las fechas de generacion no entran: romperian la reproducibilidad.

Seguridad: el nombre de cada figura se valida contra una lista cerrada (`[A-Za-z0-9._-]`,
extension png/jpg, sin separadores ni `..`) y debe estar referenciado en el .tex; todo lo
demas hace fallar la exportacion en vez de escribirse. Los nombres reales los fabrica
`paper_latex._figure` (`fig-<sha1>.<ext>`), pero este modulo no se fia de ello.
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import zipfile
from typing import Any, Dict, Optional

from app.modules.agents.adapters.csl_json import references_to_csl
from app.modules.agents.adapters.paper_latex import LatexExport, cite_key

MAIN_TEX = "main.tex"
MANIFEST = "MANIFEST.json"
_FIXED_DATE = (1980, 1, 1, 0, 0, 0)
_FILE_MODE = (0o100644) << 16
_SAFE_FIGURE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}\.(?:png|jpg)$")
_SAFE_TEMPLATE_FILE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}\.(?:sty|cls)$")
_SAFE_BIB = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,63}$")


class PackageError(ValueError):
    """El paquete no se puede construir de forma segura."""


def version_hash(*, title: str, abstract: str, body: str, authors: Any, scientific_format: str,
                 template: str) -> str:
    """sha256 de la version exportada: el texto fuente y lo que decide el .tex.

    No incluye el modo (final/borrador): es la identidad del contenido, no de como se entrega.
    """
    canon = json.dumps(
        {"title": title or "", "abstract": abstract or "", "body": body or "", "authors": authors or [],
         "scientific_format": scientific_format or "", "template": template or ""},
        ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _entry(zf: zipfile.ZipFile, name: str, data: bytes) -> None:
    info = zipfile.ZipInfo(name, date_time=_FIXED_DATE)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.create_system = 3
    info.external_attr = _FILE_MODE
    zf.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)


def build_zip(export: LatexExport, *, version: str, template: str, draft: bool,
              extra: Optional[Dict[str, Any]] = None) -> bytes:
    """Bytes del `.zip` para un `LatexExport`. Mismo `export` y `version` -> mismos bytes."""
    if not _SAFE_BIB.fullmatch(export.bib_name or ""):
        raise PackageError("nombre de bibliografia no valido")
    tex_bytes = export.tex.encode("utf-8")
    files: Dict[str, bytes] = {MAIN_TEX: tex_bytes, f"{export.bib_name}.bib": export.bib.encode("utf-8")}
    csl_name = f"{export.bib_name}.csl.json"
    files[csl_name] = references_to_csl(export.references, draft=draft).encode("utf-8")
    for name in sorted(export.figures):
        if not _SAFE_FIGURE.fullmatch(name) or ".." in name:
            raise PackageError(f"nombre de figura no permitido: {name!r}")
        if f"figures/{name}" not in export.tex:
            raise PackageError(f"la figura {name!r} no la referencia el .tex")
        files[f"figures/{name}"] = bytes(export.figures[name])

    # Ficheros de la plantilla (T27.4): ya validados al cargar el proyecto; aqui se vuelve a exigir el
    # nombre porque este modulo no se fia de quien lo llame. Nunca pisan al .tex ni a la bibliografia.
    for name in sorted(export.template_files):
        if not _SAFE_TEMPLATE_FILE.fullmatch(name) or ".." in name or name in files:
            raise PackageError(f"nombre de fichero de plantilla no permitido: {name!r}")
        files[name] = bytes(export.template_files[name])

    manifest = {
        "format": "onprem-manuscript-package/1",
        "version_sha256": version,
        "template": template,
        "mode": "draft" if draft else "final",
        "main": MAIN_TEX,
        "bibliography": f"{export.bib_name}.bib",
        "csl_json": csl_name,
        # Citas del .tex a referencias que no estan en la biblioteca verificada (no se inventa entrada).
        "omitted_references": [cite_key(n) for n in export.omitted],
        "files": {n: _sha(d) for n, d in files.items()},
    }
    manifest.update(extra or {})
    manifest_bytes = (json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name in (MAIN_TEX, f"{export.bib_name}.bib"):
            _entry(zf, name, files[name])
        _entry(zf, MANIFEST, manifest_bytes)
        _entry(zf, csl_name, files[csl_name])
        for name in sorted(n for n in files if n.startswith("figures/")):
            _entry(zf, name, files[name])
        for name in sorted(export.template_files):
            _entry(zf, name, files[name])
    return buf.getvalue()
