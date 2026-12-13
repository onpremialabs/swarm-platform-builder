"""El proyecto del sistema pasa a ser «Paper científico» (#863).

Solo datos. El proyecto de sistema de tipo revista pasa a ser un proyecto normal y conserva todo.
Para que nadie deje de verlo, se concede acceso a quien lo veía **por ser de sistema**: toda cuenta
que no es admin (ve todo) ni lector (solo ve el proyecto que tiene asignado). El nuevo proyecto de
sistema lo crea el arranque de la aplicación.

Revision ID: 0021_system_project_paper
Revises: 0020_project_designs
"""
from datetime import datetime
from uuid import uuid4

import sqlalchemy as sa
from alembic import op

revision = "0021_system_project_paper"
down_revision = "0020_project_designs"
branch_labels = None
depends_on = None

projects = sa.table(
    "projects",
    sa.column("id", sa.Uuid()),
    sa.column("use_case_type", sa.String()),
    sa.column("is_system", sa.Boolean()),
)
users = sa.table("users", sa.column("id", sa.Uuid()), sa.column("role", sa.String()))
access = sa.table(
    "user_project_access",
    sa.column("id", sa.Uuid()),
    sa.column("user_id", sa.Uuid()),
    sa.column("project_id", sa.Uuid()),
    sa.column("created_at", sa.DateTime()),
)


def upgrade() -> None:
    conn = op.get_bind()
    # `cast` a texto: en Postgres las columnas son enums nativos y no se comparan con varchar.
    tipo = sa.cast(projects.c.use_case_type, sa.String())
    rol = sa.cast(users.c.role, sa.String())
    afectados = conn.execute(
        sa.select(projects.c.id).where(
            projects.c.is_system == sa.true(), tipo == "ALEJANDRIA_MAGAZINE"
        )
    ).scalars().all()
    if not afectados:
        return
    cuentas = conn.execute(
        sa.select(users.c.id).where(sa.func.lower(rol).notin_(["admin", "lector"]))
    ).scalars().all()
    for project_id in afectados:
        ya = set(conn.execute(
            sa.select(access.c.user_id).where(access.c.project_id == project_id)
        ).scalars().all())
        nuevos = [
            {"id": uuid4(), "user_id": u, "project_id": project_id, "created_at": datetime.utcnow()}
            for u in cuentas if u not in ya
        ]
        if nuevos:
            conn.execute(access.insert(), nuevos)
        conn.execute(
            projects.update().where(projects.c.id == project_id).values(is_system=False)
        )


def downgrade() -> None:
    # Los accesos concedidos se quedan: no se distinguen de los que dio un admin.
    conn = op.get_bind()
    tipo = sa.cast(projects.c.use_case_type, sa.String())
    revista = conn.execute(
        sa.select(projects.c.id).where(tipo == "ALEJANDRIA_MAGAZINE")
    ).scalars().first()
    if revista is not None:
        conn.execute(projects.update().where(projects.c.id == revista).values(is_system=True))
