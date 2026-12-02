"""Tipo de documento al declarar «aportado por el autor» (SPEC-032 AC17 / #725).

No hay tests de componente: la lógica vive en `authorProvided.js` (pura, `node --test`) y aquí
se comprueba el cableado: el cliente la usa, la interfaz ofrece el selector y los tipos
coinciden con los del backend.
"""
import shutil
import subprocess
from pathlib import Path

import pytest

from app.models.library_document import DOCUMENT_TYPES

PLATAFORMA = Path(__file__).resolve().parents[2] / "frontend" / "src" / "platform"


def _txt(p: Path) -> str:
    return p.read_text(encoding="utf-8")


@pytest.mark.skipif(shutil.which("node") is None, reason="node no está instalado")
def test_logica_con_node():
    r = subprocess.run(["node", "--test", str(PLATAFORMA / "authorProvided.test.mjs")],
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr


def test_los_tipos_del_frontend_son_los_del_backend():
    import re
    js = _txt(PLATAFORMA / "authorProvided.js")
    tipos = re.search(r"DOCUMENT_TYPES = \[(.*?)\]", js).group(1)
    assert tuple(re.findall(r"'(\w+)'", tipos)) == tuple(DOCUMENT_TYPES)


def test_cliente_y_panel_estan_cableados():
    assert "authorProvidedPayload(declared, documentType)" in _txt(PLATAFORMA / "api" / "agents.js")
    panel = _txt(PLATAFORMA / "components" / "library" / "LibraryRecordsPanel.jsx")
    assert "AuthorProvidedModal" in panel and "documentTypeKey(record.document_type)" in panel
