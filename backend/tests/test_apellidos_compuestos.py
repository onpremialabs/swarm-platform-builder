"""Los apellidos compuestos se citan enteros (#837)."""
import pytest

from app.modules.agents.adapters.paper_latex import references_to_bibtex
from app.platform.citation_style import surnames


@pytest.mark.parametrize("authors,expected", [
    ("Luis Alberto San Martín", ["San Martín"]),
    ("San Martín, Luis Alberto", ["San Martín"]),
    ("María de la Cruz", ["de la Cruz"]),
    ("Ludwig van Beethoven", ["van Beethoven"]),
    ("John Smith", ["Smith"]),
    ("Gabriel García Márquez", ["Márquez"]),
    ("Luis San Martín; Ana Pérez", ["San Martín", "Pérez"]),
])
def test_surnames(authors, expected):
    assert surnames(authors) == expected


def test_bib_delivers_compound_surname_first():
    bib = references_to_bibtex([{"title": "T", "authors": "Luis Alberto San Martín", "year": "2026"}])
    assert "author = {San Martín, Luis Alberto}" in bib
