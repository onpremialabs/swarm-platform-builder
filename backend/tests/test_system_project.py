"""El proyecto del sistema es «Paper científico» y el anterior se conserva (#863)."""
import os
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import pytest
import sqlalchemy as sa

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{(BACKEND / 'tests' / 'test_system_project.db').as_posix()}"
os.environ.setdefault("DEBUG", "true")
os.environ.setdefault("SECRET_KEY", "ci-secret-not-for-prod")


def _alembic(url: str, *args: str) -> None:
    env = {**os.environ, "DATABASE_URL": url, "DEBUG": "true", "SECRET_KEY": "ci-secret-not-for-prod"}
    hecho = subprocess.run(
        [sys.executable, "-m", "alembic", *args], cwd=BACKEND, env=env, capture_output=True, text=True
    )
    assert hecho.returncode == 0, hecho.stderr


def test_la_migracion_conserva_el_proyecto_anterior_y_su_acceso(tmp_path):
    ruta = (tmp_path / "m.db").as_posix()
    url = f"sqlite+aiosqlite:///{ruta}"
    _alembic(url, "upgrade", "0020_project_designs")

    motor = sa.create_engine(f"sqlite:///{ruta}")
    revista, admin, redactor, lector = (uuid4().hex for _ in range(4))
    with motor.begin() as conn:
        for uid, rol in ((admin, "admin"), (redactor, "redactor"), (lector, "lector")):
            conn.execute(sa.text(
                "insert into users (id, email, hashed_password, full_name, role, is_active, "
                "created_at, updated_at) values (:id, :email, 'x', 'x', :rol, 1, "
                "current_timestamp, current_timestamp)"
            ), {"id": uid, "email": f"{rol}@x", "rol": rol})
        conn.execute(sa.text(
            "insert into projects (id, name, description, use_case_type, is_system, theme, "
            "created_at, updated_at) values (:id, 'AlejandrIA Magazine', '', "
            "'ALEJANDRIA_MAGAZINE', 1, '{}', current_timestamp, current_timestamp)"
        ), {"id": revista})

    _alembic(url, "upgrade", "head")

    with motor.connect() as conn:
        nombre, sistema, tipo = conn.execute(
            sa.text("select name, is_system, use_case_type from projects")
        ).one()
        concedidos = [r[0] for r in conn.execute(sa.text("select user_id from user_project_access"))]
    assert (nombre, tipo) == ("Publicaciones", "PUBLICACIONES")
    assert not sistema
    assert concedidos == [redactor]


@pytest.mark.asyncio
async def test_el_arranque_crea_el_proyecto_de_sistema_paper_una_sola_vez():
    from sqlalchemy import select

    from app.core.database import AsyncSessionLocal, Base, engine
    from app.main import ensure_system_project
    from app.models import ProjectModel, ProjectUseCaseType

    # Esquema limpio con `create_all`: en la suite completa el motor ya apunta a la base de otro
    # test, y aplicar migraciones sobre sus tablas falla.
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    primero = await ensure_system_project()
    assert await ensure_system_project() == primero

    async with AsyncSessionLocal() as session:
        proyecto = (await session.execute(
            select(ProjectModel).where(ProjectModel.id == primero)
        )).scalar_one()
    assert proyecto.name == "Paper científico"
    assert proyecto.use_case_type == ProjectUseCaseType.PAPER_CIENTIFICO
    assert proyecto.is_system
