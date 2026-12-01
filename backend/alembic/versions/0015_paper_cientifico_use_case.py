"""use_case_type gana PAPER_CIENTIFICO (SPEC-039 / T27.6 / AC7)

Revision ID: 0015_paper_cientifico_use_case
Revises: 0014_agent_plan_launches

`ProjectUseCaseType` no declara ``values_callable``: en Postgres la etiqueta del enum
nativo es el **nombre** del miembro (``PAPER_CIENTIFICO``). En SQLite el enum es un
``VARCHAR`` sin restricción y no hay nada que añadir.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0015_paper_cientifico_use_case"
down_revision: Union[str, Sequence[str], None] = "0014_agent_plan_launches"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE projectusecasetype ADD VALUE IF NOT EXISTS 'PAPER_CIENTIFICO'")


def downgrade() -> None:
    # Postgres no quita etiquetas de un enum sin recrear el tipo; dejarla es inocuo.
    pass
