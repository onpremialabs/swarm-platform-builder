"""#766: «[F2] y [F2]» y «**[F1] Título [F1]**» no deben salir como citas dobles."""
from app.platform import citation_style as cs, manuscript

MAPA = {"F1": {"doc_id": "d1"}, "F2": {"doc_id": "d2"}}
REFS = {
    "d1": (1, {"authors": "Prince, Michael; Felder, Richard", "year": "2004", "title": "T1"}),
    "d2": (2, {"authors": "Freeman, Scott; Eddy, Sarah", "year": "2014", "title": "T2"}),
}


def _conv(texto, estilo="apa"):
    return cs.convert_citation_markers(texto, MAPA, REFS, estilo).text


def test_marcadores_identicos_con_y_se_colapsan():
    assert _conv("Hay efecto [F2] y [F2].") == "Hay efecto (Freeman & Eddy, 2014)."


def test_marcadores_identicos_con_coma_o_contiguos_se_colapsan():
    assert _conv("Hay efecto [F2], [F2].") == "Hay efecto (Freeman & Eddy, 2014)."
    assert _conv("Hay efecto [F2] [F2].") == "Hay efecto (Freeman & Eddy, 2014)."


def test_marcadores_distintos_no_se_tocan():
    out = _conv("A [F1] y [F2].")
    assert "(Prince & Felder, 2004) y (Freeman & Eddy, 2014)" in out


def test_doble_cita_en_lista_de_estudios():
    out = _conv("- **[F1] Does Active Learning Work? [F1]**\n- **[F2] Otro [F2]**")
    assert out == "- **(Prince & Felder, 2004) Does Active Learning Work?**\n- **(Freeman & Eddy, 2014) Otro**"


def test_cita_mid_linea_no_se_considera_doble():
    assert _conv("Ver [F1] el estudio [F1] completo.").count("Prince & Felder, 2004") == 2


def test_is_lossless_sigue_pasando_al_quitar_duplicados():
    original = "Hay efecto [F2] y [F2].\n\n- **[F1] Titulo [F1]**"
    convertido = _conv(original)
    assert manuscript.is_lossless(original, convertido).ok
