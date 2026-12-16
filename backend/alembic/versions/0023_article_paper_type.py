"""Tipo de paper, descripción de la ejecución y componentes en el artículo (SPEC-046 / T34.2).

Las tres columnas son nulas: los artículos previos quedan con el tipo por defecto.

Revision ID: 0023_article_paper_type
Revises: 0022_rename_publicaciones
"""
import sqlalchemy as sa
from alembic import op

revision = "0023_article_paper_type"
down_revision = "0022_rename_publicaciones"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("articles", sa.Column("paper_type", sa.String(length=50), nullable=True))
    op.add_column("articles", sa.Column("run_description", sa.Text(), nullable=True))
    op.add_column("articles", sa.Column("components", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("articles") as batch:
        batch.drop_column("components")
        batch.drop_column("run_description")
        batch.drop_column("paper_type")
