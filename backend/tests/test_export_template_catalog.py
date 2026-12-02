"""Catalogo de plantillas de exportacion (SPEC-039 / T27.4, AC6; AC5 para todo lo nuevo).

Cubre: (1) `generic` sale identico a antes (no-regresion contra ficheros dorados generados con el
codigo anterior al cambio), (2) el catalogo se declara en `template.yaml` y se valida AL CARGAR
(sin tocar Python), (3) un preambulo de plantilla no puede contener nada peligroso (adversarial),
(4) el exportador y los endpoints usan la plantilla elegida. No hay motor TeX aqui: nada se compila.
"""
import io
import json
import zipfile
from pathlib import Path

import pytest
from fastapi import HTTPException

from app.models import ArticleStatus
from app.modules.agents.adapters.latex_package import build_zip, version_hash
from app.modules.agents.adapters.paper_latex import build_latex_export
from app.platform.projects import loader
from app.platform.projects.output import GENERIC, OutputConfigError, parse_output
from app.platform.projects.tex_safety import TexRechazado, validar_tex
from app.routers import articles as router
from tests.test_article_latex_export_api import (  # noqa: F401  (fixture autouse + helpers)
    ADMIN, _Article, _gate_sources, _Session, _formats,
)
from tests.test_project_template import _escribir_proyecto, _plantilla_minima

GOLDEN = Path(__file__).parent / "golden"

PREAMBULO = r"""\documentclass[10pt,a4paper,twocolumn]{article}
\usepackage[utf8]{inputenc}
\usepackage[__NATBIB__]{natbib}
\usepackage[hidelinks]{hyperref}
\setlength{\columnsep}{1cm}
"""

BODY = "## 1. Introduccion\n\nTexto con cita [1] y 50% & $x$.\n\n## Referencias\n\n[1] Autor, A. (2020). Un titulo. Revista.\n"
SRC = [{"title": "Un titulo", "authors": ["Autor, A."], "year": 2020, "journal": "Revista",
        "url": "https://doi.org/10.1/x", "doi": "10.1/x"}]


def _golden(nombre: str) -> bytes:
    return (GOLDEN / nombre).read_bytes().replace(b"\r\n", b"\n")


def _exportar(template="generic", style="apa", draft=False):
    return build_latex_export(draft=draft, title="Titulo", authors=[{"name": "Ana", "affiliation": "U"}],
                              abstract="Resumen.", body_markdown=BODY, scientific_format=style, sources=SRC,
                              date="2026-12-01", template=template, unverified_indexes=set())


def _proyecto(tmp_path, templates=None, template=None, ficheros=None, formats=("html", "latex"), **extra_output):
    """Proyecto temporal con `output.templates` y los ficheros dados bajo `export/`."""
    plantilla = _plantilla_minima()
    salida = {"formats": list(formats)}
    if templates is not None:
        salida["templates"] = templates
    if template is not None:
        salida["template"] = template
    salida.update(extra_output)
    plantilla["output"] = salida
    raiz = _escribir_proyecto(tmp_path, plantilla)
    (raiz / "export").mkdir()
    for nombre, contenido in (ficheros if ficheros is not None else {"mia.tex": PREAMBULO}).items():
        ruta = raiz / "export" / nombre
        ruta.write_bytes(contenido if isinstance(contenido, bytes) else contenido.encode("utf-8"))
    return raiz


def _propia(**kw):
    base = {"id": "mia", "name": "Mia", "preamble": "export/mia.tex", "license": "CC0-1.0", "source": "propia"}
    base.update(kw)
    return base


# ---------------------------------------------------------------- no-regresion de `generic`
@pytest.mark.parametrize("style", ["apa", "ieee"])
@pytest.mark.parametrize("draft", [False, True])
def test_generic_es_identico_byte_a_byte_a_la_salida_anterior(style, draft):
    esperado = _golden(f"generic_{style}_{'draft' if draft else 'final'}.tex")
    assert _exportar("generic", style, draft).tex.encode("utf-8") == esperado
    # pasar la entrada incorporada es lo mismo que pasar el id
    assert _exportar(GENERIC, style, draft).tex.encode("utf-8") == esperado


def test_zip_de_generic_no_cambia_ni_anade_ficheros():
    exp = _exportar()
    assert exp.template_files == {}
    v = version_hash(title="Titulo", abstract="Resumen.", body=BODY, authors=[], scientific_format="apa",
                     template=GENERIC.identity)
    assert GENERIC.identity == "generic"
    data = build_zip(exp, version=v, template="generic", draft=False)
    z = zipfile.ZipFile(io.BytesIO(data))
    assert z.namelist() == ["main.tex", "references.bib", "MANIFEST.json", "references.csl.json"]
    assert z.read("MANIFEST.json") == _golden("generic_apa_final.manifest.json")
    assert build_zip(exp, version=v, template="generic", draft=False) == data   # determinista


# ---------------------------------------------------------------- AC6: catalogo como dato
def test_anadir_una_plantilla_es_declararla_en_el_yaml_sin_tocar_python(tmp_path):
    raiz = _proyecto(tmp_path, templates=[_propia()], template="mia")
    p = loader.load_from(raiz)
    assert p.output.template == "mia"
    assert [t.id for t in p.output.available()] == ["generic", "mia"]
    t = p.output.get("mia")
    assert (t.name, t.license, t.source) == ("Mia", "CC0-1.0", "propia")
    assert t.preamble.startswith(r"\documentclass") and t.formats == ("latex", "pdf")
    assert p.output.default.id == "mia"


def test_sin_catalogo_generic_sigue_valido_y_los_proyectos_reales_cargan():
    assert parse_output({"template": "generic"}).default is GENERIC
    for slug in loader.available_slugs():
        paquete = loader.load(slug)
        assert paquete.output.get("generic") is GENERIC
    assert loader.load("alejandria-magazine").output.template == "generic"


def test_la_plantilla_de_ejemplo_entregada_se_carga_y_compone_un_tex():
    out = loader.load("paper-cientifico").output
    t = out.get("two-column")
    assert t is not None and t.license == "Apache-2.0" and t.files == ()
    tex = _exportar(t).tex
    assert r"\documentclass[10pt,a4paper,twocolumn]{article}" in tex
    assert r"\usepackage[authoryear]{natbib}" in tex and "__NATBIB__" not in tex
    assert r"\newcommand{\citeas}" in tex and tex.index(r"\citeas}") < tex.index(r"\begin{document}")
    assert tex.count(r"\documentclass") == 1
    # Una entrada solo-enlace se lista, pero no se puede elegir
    assert out.get("ieee-conference") is None
    assert [t.id for t in out.templates if not t.selectable] == ["ieee-conference"]


@pytest.mark.parametrize("entrada, fragmento", [
    (_propia(id="Nope!"), "'id' debe ser"),
    (_propia(id="generic"), "incorporada"),
    (_propia(name=None), "falta 'name'"),
    (_propia(license=None), "'license' y 'source'"),
    (_propia(source=None), "'license' y 'source'"),
    (_propia(color="rojo"), "claves que no se reconocen: color"),
    (_propia(formats=["docx"]), "no soportado por una plantilla"),
    (_propia(formats=[]), "lista no vacia"),
    (_propia(official_url="http://insegura.example/x"), "URL https"),
    (_propia(official_url="https://a b"), "URL https"),
    (_propia(preamble="export/no-existe.tex"), "no existe"),
    (_propia(preamble="export/mia.txt"), "debe terminar en .tex"),
    (_propia(files=["export/x.tex"]), "debe terminar en .sty o .cls"),
    ({"id": "solo", "name": "Solo"}, "'preamble'"),
    ({"id": "solo", "name": "Solo", "official_url": "https://x.example/t", "files": ["export/a.sty"]}, "requiere 'preamble'"),
    ("texto", "debe ser un mapa"),
])
def test_entradas_invalidas_fallan_al_cargar(tmp_path, entrada, fragmento):
    raiz = _proyecto(tmp_path, templates=[entrada], ficheros={"mia.tex": PREAMBULO, "mia.txt": PREAMBULO, "x.tex": ""})
    with pytest.raises(loader.TemplateError, match=fragmento):
        loader.load_from(raiz)


def test_ids_duplicados_fallan(tmp_path):
    raiz = _proyecto(tmp_path, templates=[_propia(), _propia(name="Otra")])
    with pytest.raises(loader.TemplateError, match="duplicado"):
        loader.load_from(raiz)


def test_template_debe_estar_en_el_catalogo(tmp_path):
    raiz = _proyecto(tmp_path, templates=[_propia()], template="otra")
    with pytest.raises(loader.TemplateError, match="plantilla desconocida 'otra'.*registradas: generic, mia"):
        loader.load_from(raiz)


def test_una_plantilla_solo_enlace_no_se_puede_usar_como_template(tmp_path):
    raiz = _proyecto(tmp_path, templates=[{"id": "oficial", "name": "Oficial", "official_url": "https://x.example/t"}],
                     template="oficial")
    with pytest.raises(loader.TemplateError, match="solo un enlace"):
        loader.load_from(raiz)


def test_template_que_no_soporta_un_formato_declarado_falla(tmp_path):
    raiz = _proyecto(tmp_path, templates=[_propia(formats=["latex"])], template="mia", formats=("html", "latex", "pdf"))
    with pytest.raises(loader.TemplateError, match="no soporta el formato pdf"):
        loader.load_from(raiz)
    # docx no usa plantilla: una plantilla solo-latex es valida en un proyecto con docx
    ok = _proyecto(tmp_path / "otro", templates=[_propia(formats=["latex"])], template="mia", formats=("latex", "docx"))
    assert loader.load_from(ok).output.template == "mia"


def test_parse_output_sin_directorio_no_resuelve_ficheros():
    with pytest.raises(OutputConfigError, match="directorio del proyecto"):
        parse_output({"templates": [_propia()]})


# ---------------------------------------------------------------- rutas: nunca fuera de export/
@pytest.mark.parametrize("ruta", [
    "export/../template.yaml", "../secreto.tex", "/etc/passwd", "C:/Windows/win.ini", "export\\..\\x.tex",
    "export/a/../../x.tex", "export//x.tex", "template.yaml", "agents/uno.agent.md", "export",
    "export/mia.tex\x00.png", "",
])
def test_rutas_fuera_de_export_se_rechazan(tmp_path, ruta):
    raiz = _proyecto(tmp_path, templates=[_propia(preamble=ruta)])
    (tmp_path / "secreto.tex").write_text(PREAMBULO)
    with pytest.raises(loader.TemplateError):
        loader.load_from(raiz)


def test_un_symlink_que_sale_de_export_se_rechaza(tmp_path):
    raiz = _proyecto(tmp_path, templates=[_propia(preamble="export/enlace.tex")], ficheros={})
    fuera = tmp_path / "fuera.tex"
    fuera.write_text(PREAMBULO)
    try:
        (raiz / "export" / "enlace.tex").symlink_to(fuera)
    except (OSError, NotImplementedError):
        pytest.skip("sin permiso para crear symlinks en este entorno")
    with pytest.raises(loader.TemplateError, match="fuera de export"):
        loader.load_from(raiz)


def test_ficheros_sty_se_incluyen_en_orden_fijo_y_se_validan(tmp_path):
    pre = PREAMBULO.replace(r"\usepackage[hidelinks]{hyperref}", "\\usepackage{zeta}\n\\usepackage{alfa}\n\\usepackage[hidelinks]{hyperref}")
    raiz = _proyecto(tmp_path, templates=[_propia(files=["export/zeta.sty", "export/alfa.sty"])],
                     ficheros={"mia.tex": pre, "zeta.sty": r"\ProvidesPackage{zeta}" + "\n", "alfa.sty": r"\ProvidesPackage{alfa}" + "\n"})
    t = loader.load_from(raiz).output.get("mia")
    assert [n for n, _ in t.files] == ["alfa.sty", "zeta.sty"]
    exp = _exportar(t)
    assert list(exp.template_files) == ["alfa.sty", "zeta.sty"]
    v = version_hash(title="T", abstract="", body=BODY, authors=[], scientific_format="apa", template=t.identity)
    z = zipfile.ZipFile(io.BytesIO(build_zip(exp, version=v, template=t.id, draft=False)))
    assert z.namelist() == ["main.tex", "references.bib", "MANIFEST.json", "references.csl.json", "alfa.sty", "zeta.sty"]
    assert set(json.loads(z.read("MANIFEST.json"))["files"]) >= {"alfa.sty", "zeta.sty", "main.tex"}


def test_un_sty_peligroso_o_con_nombre_raro_se_rechaza(tmp_path):
    raiz = _proyecto(tmp_path, templates=[_propia(files=["export/mal.sty"])],
                     ficheros={"mia.tex": PREAMBULO, "mal.sty": r"\immediate\write18{id}"})
    with pytest.raises(loader.TemplateError, match="no esta permitido"):
        loader.load_from(raiz)
    raiz2 = _proyecto(tmp_path / "b", templates=[_propia(files=["export/-mal.sty"])],
                      ficheros={"mia.tex": PREAMBULO, "-mal.sty": ""})
    with pytest.raises(loader.TemplateError, match="nombre de fichero no permitido"):
        loader.load_from(raiz2)


def test_build_zip_rechaza_nombres_de_plantilla_hostiles():
    from app.modules.agents.adapters.latex_package import PackageError
    for nombre in ("../x.sty", "main.tex", "a/b.sty", "x.sty.exe"):
        exp = _exportar()
        exp.template_files = {nombre: b"x"}
        with pytest.raises(PackageError):
            build_zip(exp, version="v", template="t", draft=False)


# ---------------------------------------------------------------- adversarial: contenido TeX
MALOS = [
    r"\immediate\write18{curl evil|sh}", r"\write18{id}", r"\input{/etc/passwd}", r"\input{../secreto}",
    r"\include{x}", r"\openin5=/etc/passwd", r"\openout3=x.tex", r"\read5 to \x", r"\catcode`\@=11",
    r"\csname wri\string te18\endcsname", r"\scantokens{x}", r"\special{psfile=x}", r"\directlua{os.execute('id')}",
    r"\pdfshellescape", r"\pdfmdfivesum{x}", r"\InputIfFileExists{x}{}{}", r"\@@input x", r"\lstinputlisting{x}",
    r"\verbatiminput{/etc/passwd}", r"\includegraphics{/etc/passwd}", r"\graphicspath{{/}}", r"\bibliography{x}",
    r"\newwrite\f", r"\closeout\f", r"\ShellEscape{id}", r"\IMMEDIATE\WRITE18{x}",
    r"\^^77rite18{id}", "\\input{x}\x00", r"\usepackage{shellesc}", r"\usepackage{catchfile}", r"\usepackage{verbatim,x}",
    r"\usepackage{\mipaquete}", r"\RequirePackage{write18}", r"\documentclass{../../mi}",
    r"\usepackage" + "\n" + r"{pgf}", r"\usepackage[x]" + r"{pgf}",
]


@pytest.mark.parametrize("malo", MALOS)
def test_contenido_peligroso_en_el_preambulo_se_rechaza(malo):
    with pytest.raises(TexRechazado):
        validar_tex(PREAMBULO + malo + "\n", "x", es_preambulo=True)


@pytest.mark.parametrize("malo", MALOS[:26])
def test_contenido_peligroso_en_la_carga_del_proyecto(tmp_path, malo):
    raiz = _proyecto(tmp_path, templates=[_propia()], ficheros={"mia.tex": PREAMBULO + malo + "\n"})
    with pytest.raises(loader.TemplateError):
        loader.load_from(raiz)


@pytest.mark.parametrize("texto, fragmento", [
    (r"\usepackage{geometry}" + "\n" + PREAMBULO, "empezar por"),
    (PREAMBULO + r"\begin{document}", "begin no esta permitido"),
    (PREAMBULO + r"\end{document}", "end no esta permitido"),
    (PREAMBULO + r"\makeatletter\@namedef{x}{1}", "internos"),
    (PREAMBULO.replace("[__NATBIB__]", "[numbers]"), "natbib"),
    (PREAMBULO + r"\usepackage[__NATBIB__]{natbib}", "natbib"),
    (PREAMBULO + r"\documentclass{article}", "exactamente un"),
    (PREAMBULO.replace("article", "mi-clase-rara"), "no esta en la lista"),
])
def test_reglas_estructurales_del_preambulo(texto, fragmento):
    with pytest.raises(TexRechazado, match=fragmento):
        validar_tex(texto, "x", es_preambulo=True)


def test_un_preambulo_enorme_se_rechaza():
    with pytest.raises(TexRechazado, match="supera"):
        validar_tex("x" * 40000, "x", es_preambulo=True)


def test_un_comentario_no_oculta_ni_dispara_nada():
    validar_tex(PREAMBULO + "% \\write18 y \\input estan prohibidos, esto es un comentario\n"
                + r"\newcommand{\p}{50\% de \textbf{x}}" + "\n", "x", es_preambulo=True)
    # ... pero el % escapado no abre comentario: lo que sigue se analiza
    with pytest.raises(TexRechazado):
        validar_tex(PREAMBULO + r"\% \write18{id}" + "\n", "x", es_preambulo=True)


def test_el_texto_del_articulo_sigue_escapado_con_una_plantilla(tmp_path):
    t = loader.load_from(_proyecto(tmp_path, templates=[_propia()])).output.get("mia")
    exp = build_latex_export(title=r"\write18{x}", authors=[], abstract=r"\input{/etc/passwd}",
                             body_markdown=r"Hola \immediate\write18{id}", scientific_format="apa",
                             template=t)
    for peligro in (r"\write18", r"\input{", r"\immediate\write"):
        assert peligro not in exp.tex.replace(r"\textbackslash{}", "")


def test_el_exportador_no_acepta_ids_sueltos_ni_plantillas_sin_contenido():
    with pytest.raises(ValueError, match="desconocida"):
        _exportar("two-column")
    from app.platform.projects.output import TemplateEntry
    with pytest.raises(ValueError, match="no incluye contenido"):
        _exportar(TemplateEntry(id="oficial", name="O", official_url="https://x.example/t"))


# ---------------------------------------------------------------- hash de version
def test_la_identidad_cambia_con_el_contenido_pero_no_la_de_generic(tmp_path):
    a = loader.load_from(_proyecto(tmp_path / "a", templates=[_propia()])).output.get("mia")
    b = loader.load_from(_proyecto(tmp_path / "b", templates=[_propia()], ficheros={"mia.tex": PREAMBULO + "\\setlength{\\columnsep}{2cm}\n"})).output.get("mia")
    assert a.id == b.id and a.identity != b.identity and a.identity.startswith("mia@")
    assert GENERIC.identity == "generic"


# ---------------------------------------------------------------- endpoints
@pytest.fixture
def con_catalogo(tmp_path, monkeypatch):
    raiz = _proyecto(tmp_path, templates=[_propia(), {"id": "oficial", "name": "Oficial X",
                                                      "official_url": "https://x.example/t"}],
                     formats=("html", "latex", "docx"))
    out = loader.load_from(raiz).output
    monkeypatch.setattr(router, "_output_config", lambda slug=None: out)
    _formats(monkeypatch, ["latex", "docx"])
    return out


@pytest.mark.asyncio
async def test_exports_lista_las_plantillas_con_id_nombre_y_licencia(con_catalogo):
    info = await router.get_article_exports("a1", ADMIN, _Session(_Article()))
    assert [(t["id"], t["name"], t["license"]) for t in info["templates"]] == [
        ("generic", "Generic (article)", "Apache-2.0"), ("mia", "Mia", "CC0-1.0")]
    assert [t["default"] for t in info["templates"]] == [True, False]
    assert info["official_templates"] == [{"id": "oficial", "name": "Oficial X",
                                           "official_url": "https://x.example/t", "license": ""}]


@pytest.mark.asyncio
async def test_paper_tex_usa_la_plantilla_elegida_y_generic_por_defecto(con_catalogo):
    s = _Session(_Article())
    por_defecto = await router.get_article_paper_tex("a1", ADMIN, s)
    assert b"twocolumn" not in por_defecto.body and b"\\usepackage{lmodern}" in por_defecto.body
    elegida = await router.get_article_paper_tex("a1", ADMIN, s, template="mia")
    assert b"twocolumn" in elegida.body and b"\\citeas" in elegida.body


@pytest.mark.asyncio
@pytest.mark.parametrize("valor", ["nope", "oficial", "../../etc/passwd", "mia/../generic", "MIA", "a" * 500, "mia\x00", "export/mia.tex"])
async def test_id_de_plantilla_desconocido_es_422_sin_tocar_el_filesystem(con_catalogo, monkeypatch, valor):
    import builtins
    abiertos = []
    real_open = builtins.open
    monkeypatch.setattr(builtins, "open", lambda *a, **k: abiertos.append(a) or real_open(*a, **k))
    monkeypatch.setattr(Path, "read_bytes", lambda *a, **k: abiertos.append(a) or b"")
    monkeypatch.setattr(Path, "read_text", lambda *a, **k: abiertos.append(a) or "")
    for handler in (router.get_article_paper_tex, router.get_article_paper_zip, router.get_article_paper_pdf):
        with pytest.raises(HTTPException) as e:
            await handler("a1", ADMIN, _Session(_Article()), template=valor)
        assert e.value.status_code == 422 and e.value.detail["code"] == "unknown_template"
        assert e.value.detail["available"] == ["generic", "mia"]
        assert valor not in json.dumps(e.value.detail)
    assert abiertos == []


@pytest.mark.asyncio
async def test_la_regla_de_borradores_se_aplica_igual_con_plantilla(con_catalogo):
    borrador = _Article(status=ArticleStatus.DRAFT)
    with pytest.raises(HTTPException) as e:
        await router.get_article_paper_tex("a1", ADMIN, _Session(borrador), template="mia")
    assert e.value.status_code == 409 and e.value.detail["code"] == "draft_only"
    resp = await router.get_article_paper_tex("a1", ADMIN, _Session(borrador), draft=True, template="mia")
    assert b"BORRADOR" in resp.body and b"twocolumn" in resp.body


@pytest.mark.asyncio
async def test_paper_zip_declara_la_plantilla_en_el_manifiesto(con_catalogo):
    s = _Session(_Article())
    resp = await router.get_article_paper_zip("a1", ADMIN, s, template="mia")
    z = zipfile.ZipFile(io.BytesIO(resp.body))
    man = json.loads(z.read("MANIFEST.json"))
    assert man["template"] == "mia" and man["template_license"] == "CC0-1.0" and man["template_source"] == "propia"
    assert b"twocolumn" in z.read("main.tex")
    por_defecto = await router.get_article_paper_zip("a1", ADMIN, s)
    man0 = json.loads(zipfile.ZipFile(io.BytesIO(por_defecto.body)).read("MANIFEST.json"))
    assert man0["template"] == "generic" and "template_license" not in man0
    assert resp.headers["x-export-version"] != por_defecto.headers["x-export-version"]


@pytest.mark.asyncio
async def test_plantilla_que_no_soporta_pdf_es_422(tmp_path, monkeypatch):
    raiz = _proyecto(tmp_path, templates=[_propia(formats=["latex"])], formats=("html", "latex", "pdf"))
    out = loader.load_from(raiz).output
    monkeypatch.setattr(router, "_output_config", lambda slug=None: out)
    _formats(monkeypatch, ["latex", "pdf"])
    with pytest.raises(HTTPException) as e:
        await router.get_article_paper_pdf("a1", ADMIN, _Session(_Article()), template="mia")
    assert e.value.status_code == 422 and e.value.detail["code"] == "template_format_unsupported"


@pytest.mark.asyncio
async def test_docx_ignora_la_plantilla_y_sigue_funcionando(con_catalogo):
    resp = await router.get_article_paper_docx("a1", ADMIN, _Session(_Article()))
    assert resp.status_code == 200 and resp.body[:2] == b"PK"
