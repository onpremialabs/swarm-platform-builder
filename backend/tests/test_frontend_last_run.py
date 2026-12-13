"""#833: el diálogo de ejecución recuerda lo escrito."""
import shutil
import subprocess
from pathlib import Path

import pytest

PLATAFORMA = Path(__file__).resolve().parents[2] / "frontend" / "src" / "platform"


@pytest.mark.skipif(not shutil.which("node"), reason="requiere node")
def test_ultima_ejecucion_con_node():
    r = subprocess.run(["node", "--test", str(PLATAFORMA / "lastRun.test.mjs")],
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr


def test_el_flow_designer_la_usa():
    fuente = (PLATAFORMA / "pages" / "FlowDesignerPage.jsx").read_text(encoding="utf-8")
    assert "loadLastRun(" in fuente and "saveLastRun(" in fuente
