"""articles.self_approved: la aprobación la dio quien lanzó el pipeline (SPEC-032 / T20.17 / AC18)

Revision ID: 0017_article_self_approved
Revises: 0016_library_document_type

Los artículos existentes quedan en `false`: hasta ahora la autoaprobación solo era posible con
`DEBUG`, y no se registraba.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0017_article_self_approved"
down_revision: Union[str, Sequence[str], None] = "0016_library_document_type"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("articles", schema=None) as batch_op:
        batch_op.add_column(sa.Column(
            "self_approved", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    with op.batch_alter_table("articles", schema=None) as batch_op:
        batch_op.drop_column("self_approved")
