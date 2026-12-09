"""«Fuente: autor, año» se contrasta con la fuente del marcador [F#] (#740)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.platform.citation_attribution import check_source_attribution  # noqa: E402

MAPA = {"F1": {"doc_id": "d-perez"}, "F2": {"doc_id": "d-soto"}, "F3": {"doc_id": "d-perez"}}
FUENTES = [
    {"doc_id": "d-perez", "authors": "Pérez, J.", "year": "2024"},
    {"doc_id": "d-soto", "authors": "Soto, M.; Lara, P.", "year": "2023"},
]


def test_autor_distinto_al_del_documento_se_detecta():
    r = check_source_attribution("- **Fuente:** Rojas, 2024 [F3]", MAPA, FUENTES)
    assert len(r) == 1 and r[0]["reasons"] == ["author_mismatch"]
    assert r[0]["cite_id"] == "F3" and r[0]["doc_id"] == "d-perez"


def test_autor_correcto_de_otro_documento_se_detecta():
    # F2 apunta al documento de Soto aunque se rotule «Pérez».
    r = check_source_attribution("Fuente: Pérez, 2024 [F2]", MAPA, FUENTES)
    assert r and "author_mismatch" in r[0]["reasons"] and "year_mismatch" in r[0]["reasons"]


def test_anio_distinto_se_detecta():
    r = check_source_attribution("- Fuente: Perez, 2019 [F1]", MAPA, FUENTES)
    assert [x["reasons"] for x in r] == [["year_mismatch"]]


def test_coincidente_sin_acentos_y_et_al_no_avisa():
    assert check_source_attribution("- **Fuente:** Perez et al., 2024 [F1]", MAPA, FUENTES) == []
    assert check_source_attribution("Fuente: Soto y Lara (2023) [F2]", MAPA, FUENTES) == []


def test_marcador_en_la_linea_anterior():
    r = check_source_attribution("La HbA1c bajó [F3].\n- Fuente: Rojas, 2024", MAPA, FUENTES)
    assert len(r) == 1


def test_sin_metadatos_o_sin_marcador_no_inventa():
    assert check_source_attribution("Fuente: Rojas, 2024 [F1]", MAPA, [{"doc_id": "d-perez"}]) == []
    assert check_source_attribution("Fuente: Rojas, 2024 [F9]", MAPA, FUENTES) == []
    assert check_source_attribution("Fuente: Rojas, 2024", MAPA, FUENTES) == []
