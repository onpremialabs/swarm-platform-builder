"""Las tablas confirmadas del autor valen como origen de cifras (SPEC-046 T34.8 + T34.9, AC17)."""
from types import SimpleNamespace

from app.platform import author_tables
from app.platform import proposal_tables as pt
from app.platform.publication_gate import unsourced_figures as uf


def _articulo(*tablas):
    return SimpleNamespace(title="Diseño", run_description="", proposal_text="", components=[],
                           proposal_tables=list(tablas))


def _tabla(estado, celda="p95: 1280 ms"):
    return {"id": "t1", "status": estado, "caption": "Latencia", "header": ["Métrica", "Valor"],
            "rows": [["latencia", celda]], "readable": True}


def test_el_modulo_se_registra_como_proveedor_de_origenes_al_importarse():
    assert author_tables.origin_texts in uf._PROVIDERS


def test_una_tabla_confirmada_aporta_titulo_cabecera_y_celdas():
    textos = author_tables.origin_texts(_articulo(_tabla(pt.CONFIRMED)))
    assert any("1280" in t for t in textos) and "Latencia" in textos


def test_pendientes_y_descartadas_no_valen_de_origen():
    for estado in (pt.PENDING, pt.DISCARDED):
        assert author_tables.origin_texts(_articulo(_tabla(estado))) == []


def test_una_cifra_de_una_tabla_confirmada_deja_de_ser_sin_origen():
    from test_unsourced_figures import _cifras

    texto = "La latencia p95 medida fue de 1280 ms."
    assert _cifras(texto, uf.origin_texts(_articulo(_tabla(pt.CONFIRMED))))[0] == []
    assert _cifras(texto, uf.origin_texts(_articulo(_tabla(pt.PENDING))))[0] == ["1280"]


def test_cambiar_las_tablas_cambia_la_huella_de_origenes_y_obliga_a_reevaluar():
    a = uf.origins_sha256(_articulo(_tabla(pt.CONFIRMED, "p95: 1280 ms")))
    b = uf.origins_sha256(_articulo(_tabla(pt.CONFIRMED, "p95: 900 ms")))
    c = uf.origins_sha256(_articulo(_tabla(pt.DISCARDED)))
    assert len({a, b, c}) == 3
