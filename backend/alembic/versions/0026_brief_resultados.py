"""Ficha del estudio y datos de resultados con huella (SPEC-033 / T21.1).

`articles.study_brief` (JSON nulo) y la tabla `article_results_items`. Aditiva: los artículos
previos quedan sin ficha ni resultados.

Revision ID: 0026_brief_resultados
Revises: 0025_article_proposal_tables
"""
import sqlalchemy as sa
from alembic import op

revision = "0026_brief_resultados"
down_revision = "0025_article_proposal_tables"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("articles", sa.Column("study_brief", sa.JSON(none_as_null=True), nullable=True))
    op.create_table(
        "article_results_items",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("article_id", sa.UUID(), nullable=False),
        sa.Column("item_key", sa.String(length=32), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("label", sa.String(length=255), nullable=False),
        sa.Column("content", sa.JSON(), nullable=False),
        sa.Column("content_sha256", sa.String(length=64), nullable=False),
        sa.Column("source_filename", sa.String(length=255), nullable=True),
        sa.Column("source_sha256", sa.String(length=64), nullable=True),
        sa.Column("uploaded_by", sa.UUID(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("kind IN ('table', 'metric')", name="ck_article_results_items_kind"),
        sa.ForeignKeyConstraint(["article_id"], ["articles.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["uploaded_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("article_id", "item_key", name="uq_article_results_items_key"),
    )
    with op.batch_alter_table("article_results_items") as batch:
        batch.create_index(batch.f("ix_article_results_items_article_id"), ["article_id"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("article_results_items") as batch:
        batch.drop_index(batch.f("ix_article_results_items_article_id"))
    op.drop_table("article_results_items")
    with op.batch_alter_table("articles") as batch:
        batch.drop_column("study_brief")
