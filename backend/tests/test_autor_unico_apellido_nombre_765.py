"""#765 — «Prince, Michael» (un autor, sin «;») no se parte en dos."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///:memory:")

from app.modules.agents.adapters.doc_metadata import extract_doc_metadata  # noqa: E402
from app.platform.library_upload import split_authors  # noqa: E402


def test_un_autor_apellido_nombre():
    assert split_authors("Prince, Michael") == ["Prince, Michael"]
    assert split_authors("Prince, Michael.") == ["Prince, Michael."]


def test_linea_rotulada_de_extremo_a_extremo():
    meta = extract_doc_metadata("doc.txt", b"", "Autores: Prince, Michael.\nAnio: 2004")
    assert [a.rstrip(".") for a in split_authors(meta["authors"])] == ["Prince, Michael"]


def test_forma_antigua_dos_apellidos_se_escribe_con_separador():
    assert split_authors("Smith; Lee") == ["Smith", "Lee"]
    assert split_authors("Smith and Lee") == ["Smith", "Lee"]
    assert split_authors("Smith, Lee;") == ["Smith, Lee"]


def test_contrato_anterior_intacto():
    assert split_authors("Soto, Perez, Lopez") == ["Soto", "Perez", "Lopez"]
    assert split_authors("Soto, Perez y Lopez") == ["Soto", "Perez", "Lopez"]
    assert split_authors("A, B; C, D") == ["A, B", "C, D"]
    assert split_authors(["A", "B"]) == ["A", "B"]
