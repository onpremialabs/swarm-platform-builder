"""Propuesta del autor en el artículo (SPEC-046 / T34.10).

Tres columnas nulas: nombre del archivo, texto extraído y fecha. Los artículos previos quedan
sin propuesta.

Revision ID: 0024_article_author_proposal
Revises: 0023_article_paper_type
"""
import sqlalchemy as sa
from alembic import op

revision = "0024_article_author_proposal"
down_revision = "0023_article_paper_type"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("articles", sa.Column("proposal_filename", sa.String(length=255), nullable=True))
    op.add_column("articles", sa.Column("proposal_text", sa.Text(), nullable=True))
    op.add_column("articles", sa.Column("proposal_uploaded_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("articles") as batch:
        batch.drop_column("proposal_uploaded_at")
        batch.drop_column("proposal_text")
        batch.drop_column("proposal_filename")
