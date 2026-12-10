"""project_templates y use_case_type GENERATED (SPEC-045 / T33.4, #795)

Revision ID: 0019_project_templates
Revises: 0018_agent_profile_archetype

Un proyecto generado guarda su plantilla y sus perfiles en la base, no en `backend/projects/`.
En Postgres la etiqueta del enum es el **nombre** del miembro (ver 0015).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0019_project_templates"
down_revision: Union[str, Sequence[str], None] = "0018_agent_profile_archetype"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "project_templates",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("project_id", sa.UUID(), nullable=False),
        sa.Column("template", sa.JSON(), nullable=False),
        sa.Column("profiles", sa.JSON(), nullable=False),
        sa.Column("schema_version", sa.Integer(), nullable=False),
        sa.Column("catalog_version", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_project_templates_project_id", "project_templates", ["project_id"], unique=True)
    if op.get_bind().dialect.name == "postgresql":
        with op.get_context().autocommit_block():
            op.execute("ALTER TYPE projectusecasetype ADD VALUE IF NOT EXISTS 'GENERATED'")


def downgrade() -> None:
    # La etiqueta del enum se queda: Postgres no la quita sin recrear el tipo.
    op.drop_index("ix_project_templates_project_id", table_name="project_templates")
    op.drop_table("project_templates")
