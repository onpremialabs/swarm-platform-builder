"""library_documents.document_type: tipo de documento «aportado por el autor» (SPEC-032 / T20.16 / AC17)

Revision ID: 0016_library_document_type
Revises: 0015_paper_cientifico_use_case

La estructura mínima de la clase sustituye el identificador por autores, año, título y tipo de
documento. Los documentos ya declarados reciben `other` (la persona los declaró sin elegir tipo).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0016_library_document_type"
down_revision: Union[str, Sequence[str], None] = "0015_paper_cientifico_use_case"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("library_documents", schema=None) as batch_op:
        batch_op.add_column(sa.Column("document_type", sa.String(length=16), nullable=True))
    op.execute(
        sa.text("UPDATE library_documents SET document_type = 'other' WHERE author_provided = :t")
        .bindparams(t=True)
    )


def downgrade() -> None:
    with op.batch_alter_table("library_documents", schema=None) as batch_op:
        batch_op.drop_column("document_type")
