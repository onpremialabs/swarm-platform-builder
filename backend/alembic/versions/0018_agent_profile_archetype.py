"""agent_profiles: arquetipo y límites de revisión (SPEC-045 / T33.3, #794)

Revision ID: 0018_agent_profile_archetype
Revises: 0017_article_self_approved

Los perfiles existentes quedan como agentes libres (`archetype = ""`).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0018_agent_profile_archetype"
down_revision: Union[str, Sequence[str], None] = "0017_article_self_approved"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("agent_profiles", schema=None) as batch_op:
        batch_op.add_column(sa.Column("archetype", sa.String(32), nullable=False, server_default=""))
        batch_op.add_column(sa.Column("review_threshold", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("review_max_loops", sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("agent_profiles", schema=None) as batch_op:
        batch_op.drop_column("review_max_loops")
        batch_op.drop_column("review_threshold")
        batch_op.drop_column("archetype")
