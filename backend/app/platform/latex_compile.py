"""Compilacion del .tex a PDF en un sandbox de subproceso (SPEC-044 / T32.6, AC13; ADR-0014).

Sin LLM y sin red por nuestra parte. Recibe el `LatexExport` de T32.4 y devuelve los bytes del PDF,
o una excepcion con el motivo. Nada se almacena: el directorio de trabajo es temporal y se borra
siempre (`finally`).

Medidas (el modelo de amenaza completo esta en el ADR-0014):

- **Sin shell.** Cada paso es una lista de argumentos fija; ningun contenido del articulo llega a
  una linea de comandos. Los nombres de fichero son constantes o pasan por una lista blanca.
- **`-no-shell-escape`** (+ `shell_escape=f` en el entorno), `-halt-on-error`,
  `-interaction=nonstopmode`, `-no-parse-first-line` (una primera linea `%&...` no cambia el formato).
- **Ficheros paranoicos:** `openin_any=p`, `openout_any=p`. TeX solo abre rutas relativas bajo el
  directorio de trabajo (ni absolutas ni `..`) y solo escribe ahi.
- **Entorno limpio:** solo `PATH` y variables de TeX apuntando al directorio de trabajo. No se hereda
  `os.environ` (claves de API, `SECRET_KEY`, `DATABASE_URL`...).
- **Tiempo maximo** de toda la cadena, y **tope de tamano** del directorio: al agotarse se mata
  **todo el arbol** de procesos (grupo de sesion en POSIX, `taskkill /T` en Windows).
- **Concurrencia acotada:** como mucho `MAX_CONCURRENT` compilaciones a la vez; el resto espera un
  tiempo corto y, si no hay hueco, se rechaza (`PdfBusy`) en vez de saturar la maquina.
- **Sin red:** TeX no abre sockets y la cadena no usa `\\write18`, pero eso es un supuesto del motor,
  no una garantia del sistema operativo. El aislamiento de red real es del despliegue (ver ADR).

Si el motor no esta instalado, `engine_status()` lo dice y el resto de la exportacion sigue igual.
"""
from __future__ import annotations

import logging
import os
import re
import shutil
import signal
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Sequence

logger = logging.getLogger(__name__)

ENGINE = "pdflatex"
BIBTOOL = "bibtex"
JOBNAME = "paper"

TIMEOUT_SECONDS = 60.0          # toda la cadena (pdflatex, bibtex, pdflatex x2)
MAX_WORKDIR_BYTES = 64 * 1024 * 1024
MAX_PDF_BYTES = 40 * 1024 * 1024
MAX_CONCURRENT = 2
QUEUE_WAIT_SECONDS = 5.0
POLL_SECONDS = 0.05
SUMMARY_MAX_LINES = 4
SUMMARY_LINE_MAX = 160

_SAFE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,100}$")
_PATH_LIKE = re.compile(r"(?:[A-Za-z]:)?(?:[\\/][^\s\\/'`\"]+){2,}")
_slots = threading.BoundedSemaphore(MAX_CONCURRENT)


class PdfError(Exception):
    """Base: lleva el motivo que se le muestra a la persona (sin rutas ni contenido)."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class PdfEngineUnavailable(PdfError):
    """No hay motor TeX en este despliegue (p. ej. desarrollo local sin Docker)."""


class PdfBusy(PdfError):
    """Demasiadas compilaciones a la vez."""


class PdfCompileError(PdfError):
    """El motor rechazo el documento o no produjo un PDF valido."""


class PdfTimeout(PdfCompileError):
    """La compilacion excedio el limite de tiempo (o de tamano) y se mato el arbol de procesos."""


@dataclass(frozen=True)
class EngineStatus:
    available: bool
    reason: str = ""


def engine_status() -> EngineStatus:
    missing = [n for n in (ENGINE, BIBTOOL) if shutil.which(n) is None]
    if missing:
        return EngineStatus(False, f"Motor TeX no instalado en este despliegue ({', '.join(missing)})")
    return EngineStatus(True)


def _clean_env(workdir: Path) -> dict:
    """Entorno minimo. Nada de `os.environ`: ahi viven los secretos del backend."""
    if os.name == "nt":
        path = os.environ.get("PATH", "")        # solo PATH, para localizar el motor
    else:
        path = "/usr/local/bin:/usr/bin:/bin"
    wd = str(workdir)
    return {
        "PATH": path,
        "HOME": wd,
        "TMPDIR": wd,
        "TEXMFVAR": os.path.join(wd, ".texmf-var"),
        "TEXMFCONFIG": os.path.join(wd, ".texmf-config"),
        "shell_escape": "f",
        "openin_any": "p",
        "openout_any": "p",
        "LANG": "C.UTF-8",
        "SOURCE_DATE_EPOCH": "0",
    }


def _tex_args() -> List[str]:
    return [
        ENGINE, "-no-shell-escape", "-halt-on-error", "-interaction=nonstopmode",
        "-no-parse-first-line", f"-jobname={JOBNAME}", f"{JOBNAME}.tex",
    ]


def _bibtex_args() -> List[str]:
    return [BIBTOOL, "-terse", JOBNAME]


def _kill_tree(proc) -> None:
    """Mata el proceso y todos sus descendientes (TeX puede lanzar mktexpk, kpsewhich...)."""
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                           capture_output=True, timeout=10, check=False)
        else:
            os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError, subprocess.SubprocessError):
        pass
    try:
        proc.kill()
    except Exception:  # noqa: BLE001 - ya muerto
        pass


def _dir_size(path: Path) -> int:
    total = 0
    for root, _dirs, files in os.walk(path):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total


def _run_step(args: Sequence[str], workdir: Path, deadline: float) -> int:
    """Ejecuta un paso con vigilancia de tiempo y tamano. Devuelve el codigo de salida."""
    log_path = workdir / f"{args[0]}.out"
    popen_kw = {"start_new_session": True} if os.name != "nt" else {
        "creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)}
    with open(log_path, "wb") as sink:
        proc = subprocess.Popen(
            list(args), cwd=str(workdir), env=_clean_env(workdir),
            stdin=subprocess.DEVNULL, stdout=sink, stderr=subprocess.STDOUT,
            shell=False, close_fds=True, **popen_kw,
        )
        while True:
            code = proc.poll()
            if code is not None:
                return code
            if time.monotonic() >= deadline:
                _kill_tree(proc)
                raise PdfTimeout(f"La compilacion excedio el limite de {int(TIMEOUT_SECONDS)} s y se cancelo")
            if _dir_size(workdir) > MAX_WORKDIR_BYTES:
                _kill_tree(proc)
                raise PdfTimeout("La compilacion produjo demasiada salida y se cancelo")
            time.sleep(POLL_SECONDS)


def summarize_log(text: str) -> str:
    """Motivo corto del fallo a partir del log: solo las lineas `!` (mensajes de error), sin rutas
    y sin el contexto `l.N ...` (que cita el contenido del articulo)."""
    lines = []
    for raw in (text or "").splitlines():
        if raw.startswith("!") or raw.startswith("I couldn't") or raw.startswith("I found no"):
            clean = _PATH_LIKE.sub("<ruta>", raw).strip()[:SUMMARY_LINE_MAX]
            if clean and clean not in lines:
                lines.append(clean)
        if len(lines) >= SUMMARY_MAX_LINES:
            break
    return "; ".join(lines) if lines else "el motor TeX termino con error sin mensaje reconocible"


_BIBTEX_NOISE = re.compile(
    r"^(?:This is BibTeX|Capacity:|The top-level auxiliary|The style file|Database file|Reallocating|"
    r"Warning--|while executing|\(There (?:was|were)|You've used)", re.I)


def summarize_bibtex_log(text: str) -> str:
    """Motivo del fallo de bibtex a partir del `.blg`. bibtex no usa `!`: sus errores son lineas
    sueltas («Too many commas in name 1 of ... for entry ref2», «I was expecting a `,' ...»), asi que
    se descarta el ruido conocido (cabecera, avisos, estadisticas) y se conserva el resto (#759)."""
    lines = []
    for raw in (text or "").splitlines():
        if raw.startswith("You've used"):
            break                                            # desde aqui solo hay estadisticas
        line = raw.strip()
        if not line or _BIBTEX_NOISE.match(line):
            continue
        clean = _PATH_LIKE.sub("<ruta>", line)[:SUMMARY_LINE_MAX]
        if clean not in lines:
            lines.append(clean)
        if len(lines) >= SUMMARY_MAX_LINES:
            break
    return "; ".join(lines) if lines else summarize_log(text)


def _read(path: Path) -> str:
    try:
        return path.read_bytes()[:256 * 1024].decode("utf-8", "replace")
    except OSError:
        return ""


def _write_inputs(export, workdir: Path) -> None:
    bib_name = getattr(export, "bib_name", "references")
    if not _SAFE_NAME.match(bib_name or ""):
        raise PdfCompileError("Nombre de bibliografia no valido")
    (workdir / f"{JOBNAME}.tex").write_text(export.tex, encoding="utf-8")
    (workdir / f"{bib_name}.bib").write_text(export.bib, encoding="utf-8")
    figures = getattr(export, "figures", None) or {}
    if figures:
        (workdir / "figures").mkdir()
    for name, data in figures.items():
        if not _SAFE_NAME.match(name or "") or name.startswith("."):
            logger.warning("latex_compile: figura con nombre no valido omitida")
            continue
        (workdir / "figures" / name).write_bytes(data)
    # Ficheros .sty/.cls de la plantilla elegida (T27.4), validados al cargar el proyecto; aqui se
    # exige de nuevo un nombre plano y la extension, y nunca se pisa el .tex ni el .bib.
    for name, data in (getattr(export, "template_files", None) or {}).items():
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}\.(?:sty|cls)", name or ""):
            raise PdfCompileError("Nombre de fichero de plantilla no valido")
        (workdir / name).write_bytes(data)


def _compile_in(workdir: Path, export, timeout: float) -> bytes:
    _write_inputs(export, workdir)
    deadline = time.monotonic() + timeout
    chain = [_tex_args(), None, _tex_args(), _tex_args()]    # None = bibtex (condicional)
    for step in chain:
        if step is None:
            if "\\citation" not in _read(workdir / f"{JOBNAME}.aux"):
                continue                                      # sin citas, bibtex fallaria sin motivo
            step = _bibtex_args()
        code = _run_step(step, workdir, deadline)
        if code != 0:
            name = step[0]
            log = _read(workdir / f"{JOBNAME}.log") if name == ENGINE else _read(workdir / f"{JOBNAME}.blg")
            motivo = summarize_log(log) if name == ENGINE else summarize_bibtex_log(log)
            raise PdfCompileError(f"Fallo de {name}: {motivo}")
    pdf = workdir / f"{JOBNAME}.pdf"
    if not pdf.is_file():
        raise PdfCompileError("El motor termino sin producir un PDF")
    if pdf.stat().st_size > MAX_PDF_BYTES:
        raise PdfCompileError("El PDF generado supera el tamano maximo permitido")
    data = pdf.read_bytes()
    if not data.startswith(b"%PDF"):
        raise PdfCompileError("El motor no produjo un PDF valido")
    return data


def compile_pdf(export, timeout: Optional[float] = None) -> bytes:
    """Compila `export` (LatexExport) y devuelve los bytes del PDF. Bloqueante: llamar desde un hilo.

    Raises: PdfEngineUnavailable, PdfBusy, PdfTimeout, PdfCompileError."""
    status = engine_status()
    if not status.available:
        raise PdfEngineUnavailable(status.reason)
    if not _slots.acquire(timeout=QUEUE_WAIT_SECONDS):
        raise PdfBusy("Hay demasiadas compilaciones de PDF en curso; reintenta en unos segundos")
    workdir = Path(tempfile.mkdtemp(prefix="latex-"))
    try:
        try:
            return _compile_in(workdir, export, TIMEOUT_SECONDS if timeout is None else timeout)
        except PdfError:
            raise
        except OSError as exc:
            logger.warning("latex_compile: error de E/S (%s)", type(exc).__name__)
            raise PdfCompileError("No se pudo preparar la compilacion") from exc
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
        _slots.release()
