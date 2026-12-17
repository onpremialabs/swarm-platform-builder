"""Tablas de la propuesta del autor y su revisión, en el artículo (SPEC-046 / T34.8).

Una columna JSON nula: la lista de tablas extraídas con lo que la persona decidió de cada una
(estado, sección, «mediciones», correcciones). Los artículos previos quedan sin tablas.

Revision ID: 0025_article_proposal_tables
Revises: 0024_article_author_proposal
"""
import sqlalchemy as sa
from alembic import op

revision = "0025_article_proposal_tables"
down_revision = "0024_article_author_proposal"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("articles", sa.Column("proposal_tables", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("articles") as batch:
        batch.drop_column("proposal_tables")
