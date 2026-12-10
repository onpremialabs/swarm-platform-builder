"""Sostiene las excepciones de pip-audit de orjson (#819).

PYSEC-2026-4403 a 4406 se ignoran en `.github/workflows/ci.yml` porque no hay versión
corregida y orjson solo está como dependencia de terceros. Si el backend empieza a usarlo,
la excepción deja de estar justificada y este test falla.
"""
import re
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
CI = BACKEND.parent / ".github" / "workflows" / "ci.yml"
AVISOS = ("PYSEC-2026-4403", "PYSEC-2026-4404", "PYSEC-2026-4405", "PYSEC-2026-4406")
#: `import orjson`, `from orjson import …` o las respuestas de FastAPI que lo usan por dentro.
USO = re.compile(r"^\s*(?:import|from)\s+orjson\b|\bORJSONResponse\b", re.MULTILINE)


def test_el_backend_no_usa_orjson():
    usos = [
        str(fichero.relative_to(BACKEND))
        for carpeta in ("app", "evals")
        for fichero in (BACKEND / carpeta).rglob("*.py")
        if USO.search(fichero.read_text(encoding="utf-8"))
    ]
    assert not usos, (
        f"{usos} usa orjson, que tiene vulnerabilidades sin corregir: usa `json` o quita "
        f"las excepciones {', '.join(AVISOS)} de la CI (#819)."
    )


def test_las_excepciones_estan_declaradas_en_la_ci():
    """Si se quitan de la CI, este fichero sobra: se borra con ellas."""
    ci = CI.read_text(encoding="utf-8")
    for aviso in AVISOS:
        assert f"--ignore-vuln {aviso}" in ci
