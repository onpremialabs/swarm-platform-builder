"""Compilacion a PDF en sandbox (SPEC-044 / T32.6 / AC13; ADR-0014).

AVISO: en este entorno no hay motor TeX. Casi todo se comprueba **simulando el subproceso**
(`subprocess.Popen` sustituido): lista de argumentos exacta, entorno limpio, tiempo agotado y
kill del arbol, directorio temporal borrado, fallo y motor ausente. La compilacion real solo se
ejecuta en `test_compilacion_real`, que se salta si no hay `pdflatex`/`bibtex` en PATH.
"""
import os
import shutil
from pathlib import Path

import pytest

from app.modules.agents.adapters.paper_latex import LatexExport
from app.platform import latex_compile as lc

PDF = b"%PDF-1.5\n%fake\n"


class FakeProc:
    """Un subproceso falso. `polls is None` = no termina nunca."""
    pid = 4242

    def __init__(self, polls, code):
        self._polls, self.code = polls, code
        self.killed = False

    def poll(self):
        if self.killed:
            return -9
        if self._polls is None:
            return None
        return self.code

    def kill(self):
        self.killed = True


class Sandbox:
    def __init__(self, monkeypatch, behaviour=None, hang=False):
        self.calls, self.procs, self.dirs, self.kills = [], [], [], []
        self.behaviour = behaviour or self.ok
        self.hang = hang
        monkeypatch.setattr(lc.subprocess, "Popen", self._popen)
        monkeypatch.setattr(lc, "_kill_tree", self._kill)
        monkeypatch.setattr(lc, "engine_status", lambda: lc.EngineStatus(True))
        monkeypatch.setattr(lc, "POLL_SECONDS", 0.001)

    def _kill(self, proc):
        self.kills.append(proc)
        proc.killed = True

    @staticmethod
    def ok(workdir, args):
        if args[0] == lc.ENGINE:
            (workdir / "paper.aux").write_text("\\citation{k}\n")
            (workdir / "paper.pdf").write_bytes(PDF)
        return 0

    def _popen(self, args, **kw):
        cwd = Path(kw["cwd"])
        if cwd not in self.dirs:
            self.dirs.append(cwd)
        self.calls.append((list(args), kw))
        code = self.behaviour(cwd, list(args))
        proc = FakeProc(None if self.hang else 0, code)
        self.procs.append(proc)
        return proc


def export(**kw):
    base = dict(tex="\\documentclass{article}\\begin{document}x\\end{document}", bib="@misc{k,title={t}}",
                bib_name="references", figures={"fig1.png": b"\x89PNG"})
    base.update(kw)
    return LatexExport(**base)


def test_cadena_y_argumentos_exactos(monkeypatch):
    sb = Sandbox(monkeypatch)
    assert lc.compile_pdf(export()) == PDF
    tex = ["pdflatex", "-no-shell-escape", "-halt-on-error", "-interaction=nonstopmode",
           "-no-parse-first-line", "-jobname=paper", "paper.tex"]
    assert [c[0] for c in sb.calls] == [tex, ["bibtex", "-terse", "paper"], tex, tex]


def test_sin_shell_ni_stdin_y_dentro_del_directorio_temporal(monkeypatch):
    sb = Sandbox(monkeypatch)
    lc.compile_pdf(export())
    assert len(sb.dirs) == 1
    for args, kw in sb.calls:
        assert kw["shell"] is False and isinstance(args, list)
        assert kw["stdin"] is lc.subprocess.DEVNULL
        assert Path(kw["cwd"]).name.startswith("latex-")


def test_entorno_limpio_no_hereda_secretos(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "super-secreto")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-xxx")
    monkeypatch.setenv("DATABASE_URL", "postgres://u:p@h/db")
    sb = Sandbox(monkeypatch)
    lc.compile_pdf(export())
    for _args, kw in sb.calls:
        env = kw["env"]
        assert set(env) <= {"PATH", "HOME", "TMPDIR", "TEXMFVAR", "TEXMFCONFIG", "shell_escape",
                            "openin_any", "openout_any", "LANG", "SOURCE_DATE_EPOCH"}
        assert env["shell_escape"] == "f" and env["openin_any"] == "p" and env["openout_any"] == "p"
        joined = "".join(env.values())
        assert "super-secreto" not in joined and "sk-xxx" not in joined and "postgres" not in joined
        assert env["HOME"] == str(kw["cwd"])


def test_escribe_tex_bib_y_figuras_y_borra_el_directorio(monkeypatch):
    seen = {}

    def behaviour(wd, args):
        if args[0] == lc.ENGINE and "files" not in seen:
            seen["files"] = sorted(str(p.relative_to(wd)).replace(os.sep, "/")
                                   for p in wd.rglob("*") if p.is_file())
        return Sandbox.ok(wd, args)

    sb = Sandbox(monkeypatch, behaviour)
    lc.compile_pdf(export(figures={"fig1.png": b"x", "../evil.png": b"y", ".oculta": b"z"}))
    assert "paper.tex" in seen["files"] and "references.bib" in seen["files"]
    assert "figures/fig1.png" in seen["files"]
    assert not any("evil" in f or "oculta" in f for f in seen["files"])   # nombres hostiles omitidos
    assert not sb.dirs[0].exists()                                         # borrado siempre


def test_directorio_se_borra_tambien_si_falla(monkeypatch):
    sb = Sandbox(monkeypatch, lambda wd, a: 1)
    with pytest.raises(lc.PdfCompileError):
        lc.compile_pdf(export())
    assert not sb.dirs[0].exists()


def test_sin_citas_se_omite_bibtex(monkeypatch):
    def behaviour(wd, args):
        if args[0] == lc.ENGINE:
            (wd / "paper.pdf").write_bytes(PDF)
        return 0
    sb = Sandbox(monkeypatch, behaviour)
    lc.compile_pdf(export())
    assert [c[0][0] for c in sb.calls] == ["pdflatex", "pdflatex", "pdflatex"]


def test_fallo_informa_motivo_sin_rutas_ni_contenido(monkeypatch):
    def behaviour(wd, args):
        (wd / "paper.log").write_text(
            "This is pdfTeX\n! Undefined control sequence.\n"
            "l.57 \\secretoDelUsuario{contenido sensible}\n"
            "! LaTeX Error: File foo.sty not found (/var/lib/texmf/tex/latex/foo.sty).\n")
        return 1
    Sandbox(monkeypatch, behaviour)
    with pytest.raises(lc.PdfCompileError) as ei:
        lc.compile_pdf(export())
    msg = ei.value.reason
    assert "Undefined control sequence" in msg and "foo.sty" in msg
    assert "secretoDelUsuario" not in msg and "contenido sensible" not in msg
    assert "/var/lib" not in msg


def test_tiempo_agotado_mata_el_arbol_y_no_devuelve_pdf(monkeypatch):
    sb = Sandbox(monkeypatch, hang=True)
    with pytest.raises(lc.PdfTimeout) as ei:
        lc.compile_pdf(export(), timeout=0.05)
    assert "limite" in ei.value.reason
    assert len(sb.kills) == 1 and sb.kills[0] is sb.procs[0]
    assert not sb.dirs[0].exists()


def test_demasiada_salida_cancela(monkeypatch):
    sb = Sandbox(monkeypatch, hang=True)
    monkeypatch.setattr(lc, "MAX_WORKDIR_BYTES", 10)
    with pytest.raises(lc.PdfTimeout):
        lc.compile_pdf(export(), timeout=5)
    assert sb.kills


def test_sin_pdf_o_pdf_invalido(monkeypatch):
    Sandbox(monkeypatch, lambda wd, a: 0)
    with pytest.raises(lc.PdfCompileError, match="sin producir un PDF"):
        lc.compile_pdf(export())

    def basura(wd, args):
        (wd / "paper.pdf").write_bytes(b"no soy un pdf")
        return 0
    Sandbox(monkeypatch, basura)
    with pytest.raises(lc.PdfCompileError, match="PDF valido"):
        lc.compile_pdf(export())


def test_motor_ausente(monkeypatch):
    monkeypatch.setattr(lc.shutil, "which", lambda _n: None)
    assert lc.engine_status().available is False
    with pytest.raises(lc.PdfEngineUnavailable) as ei:
        lc.compile_pdf(export())
    assert "no instalado" in ei.value.reason


def test_concurrencia_acotada(monkeypatch):
    Sandbox(monkeypatch)
    monkeypatch.setattr(lc, "QUEUE_WAIT_SECONDS", 0.01)
    held = [lc._slots.acquire() for _ in range(lc.MAX_CONCURRENT)]
    try:
        with pytest.raises(lc.PdfBusy):
            lc.compile_pdf(export())
    finally:
        for _ in held:
            lc._slots.release()
    assert lc.compile_pdf(export()) == PDF          # los huecos se liberaron


def test_nombre_de_bib_hostil_se_rechaza(monkeypatch):
    Sandbox(monkeypatch)
    with pytest.raises(lc.PdfCompileError):
        lc.compile_pdf(export(bib_name="../../etc/x"))


def test_resumen_del_log_acotado():
    log = "\n".join(f"! Error numero {i}" for i in range(20))
    assert lc.summarize_log(log).count(";") == lc.SUMMARY_MAX_LINES - 1
    assert "sin mensaje" in lc.summarize_log("todo bien")


@pytest.mark.skipif(not (shutil.which("pdflatex") and shutil.which("bibtex")),
                    reason="No hay motor TeX en PATH: la compilacion real no se ejecuta aqui")
def test_compilacion_real():
    from app.modules.agents.adapters.paper_latex import build_latex_export
    ex = build_latex_export(title="Prueba", authors=[{"name": "A. Autor"}], abstract="Resumen.",
                            body_markdown="## 1. Introduccion\n\nTexto.\n", scientific_format="apa",
                            sources=[], asset_resolver=None, date="2026-12-01", template="generic")
    assert lc.compile_pdf(ex).startswith(b"%PDF")
