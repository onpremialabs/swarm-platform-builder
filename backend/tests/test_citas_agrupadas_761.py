"""#761: con fuentes con DOI, `[F1]` y `[F1, F2]` quedaban sin convertir en estilos autor-año.

Causa demostrada aquí: los `doc_id` del mapa de citas y de `sources` SÍ coinciden (el índice
`refs_by_doc` los resuelve); lo que fallaba era escribir la cita autor-año. La biblioteca guarda los
autores como «Apellido, Nombre» y el Investigador los unía con «, », y `surnames()` daba esa lista
por ambigua (`None`) -> `_render_group` devolvía `None` y el grupo entero se dejaba sin convertir.
Un solo id ilegible arrastraba a los demás del grupo.
"""
from app.modules.agents.adapters import formateador
from app.platform import citation_style as cs

MAPA = {"F1": {"doc_id": "d1"}, "F2": {"doc_id": "d2"}, "F3": {"doc_id": "d3"}}
TEXTO = "Uno [F1]. Dos [F1, F2]. Tres [F3]."


def _fuente(i, autores, anio):
    doi = f"10.1000/x{i}"
    return {"doc_id": f"d{i}", "title": f"Titulo {i}", "authors": autores, "year": anio,
            "journal": "J", "doi": doi, "url": f"https://doi.org/{doi}",
            "doi_verification": "crossref"}


def _refs(fuentes):
    # Como el pipeline: el Formateador construye el índice desde state["sources"].
    _, refs, _ = formateador._build_references({"sources": fuentes}, lambda *a, **k: None)
    return refs


def test_doc_id_del_mapa_y_de_las_fuentes_coinciden_con_doi():
    refs = _refs([_fuente(1, "Prince, Michael", "2004"), _fuente(2, "Freeman, Scott", "2014")])
    assert set(refs) == {"d1", "d2"}          # no es un desajuste de doc_id


def test_autores_apellido_nombre_con_punto_y_coma_se_convierten_en_apa():
    refs = _refs([
        _fuente(1, "Prince, Michael; Felder, Richard M.", "2004"),
        _fuente(2, "Freeman, Scott; Eddy, Sarah L.; McDonough, Miles", "2014"),
        _fuente(3, "Deslauriers, Louis; McCarty, Logan S.", "2019"),
    ])
    r = cs.convert_citation_markers(TEXTO, MAPA, refs, "apa")
    assert r.unresolved == []
    assert r.converted == 3
    assert "[F" not in r.text
    assert "(Freeman et al., 2014; Prince & Felder, 2004)" in r.text


def test_cita_agrupada_convierte_lo_resoluble_y_senala_solo_lo_que_no():
    # F1 con un autor suelto «Apellido, Nombre» sin «;» (ambiguo): F2 sí se convierte y solo F1 se señala.
    refs = _refs([
        _fuente(1, "Prince, Michael", "2004"),
        _fuente(2, "Freeman, Scott; Eddy, Sarah L.", "2014"),
    ])
    r = cs.convert_citation_markers("Texto [F1, F2].", MAPA, refs, "apa")
    assert r.text == "Texto (Freeman & Eddy, 2014) [F1]."
    assert r.unresolved == ["F1"]
    assert r.converted == 1


def test_cita_agrupada_con_marcador_desconocido_senala_solo_ese():
    refs = _refs([_fuente(1, "Smith, J.; Lee, K.", "2020")])
    r = cs.convert_citation_markers("Texto [F1, F9].", {"F1": {"doc_id": "d1"}}, refs, "ieee")
    assert r.text == "Texto [1] [F9]."
    assert r.unresolved == ["F9"]
    assert r.converted == 1
