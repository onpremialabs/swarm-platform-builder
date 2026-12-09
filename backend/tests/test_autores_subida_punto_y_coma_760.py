"""#760 — «Apellido, Nombre; Apellido, Nombre» no se parte en nombres sueltos al subir."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///:memory:")

from app.modules.agents.adapters.doc_metadata import extract_doc_metadata  # noqa: E402
from app.platform.library_upload import split_authors  # noqa: E402

LINEA = "Autores: Freeman, Scott; Eddy, Sarah L.; McDonough, Miles"
ESPERADO = ["Freeman, Scott", "Eddy, Sarah L.", "McDonough, Miles"]


def test_punto_y_coma_conserva_apellido_nombre():
    assert split_authors("Freeman, Scott; Eddy, Sarah L.; McDonough, Miles") == ESPERADO


def test_linea_rotulada_de_extremo_a_extremo():
    meta = extract_doc_metadata("doc.txt", b"", LINEA + "\nDOI: 10.1073/pnas.1319030111\nAnio: 2014")
    assert split_authors(meta["authors"]) == ESPERADO
    assert meta["year"] == "2014"


def test_solo_comas_mantiene_comportamiento():
    assert split_authors("Soto, Perez, Lopez") == ["Soto", "Perez", "Lopez"]
    assert split_authors("Soto and Perez y Lopez") == ["Soto", "Perez", "Lopez"]
    assert split_authors(["A", "B"]) == ["A", "B"]
