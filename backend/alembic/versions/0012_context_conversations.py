"""context_conversations: diálogo del agente de contexto (SPEC-043 / T31.9)

Revision ID: 0012_context_conversations
Revises: 0011_author_provided_sources
Create Date: 2026-11-30 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0012_context_conversations'
down_revision: Union[str, Sequence[str], None] = '0011_author_provided_sources'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('context_conversations',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('article_id', sa.UUID(), nullable=False),
    sa.Column('project_id', sa.UUID(), nullable=False),
    sa.Column('user_id', sa.UUID(), nullable=True),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('turns', sa.JSON(), nullable=False),
    sa.Column('user_turns', sa.Integer(), nullable=False),
    sa.Column('context', sa.JSON(), nullable=True),
    sa.Column('failure_reason', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.Column('expires_at', sa.DateTime(), nullable=False),
    sa.CheckConstraint("status IN ('open', 'ready', 'failed')", name='ck_context_conversations_status'),
    sa.ForeignKeyConstraint(['article_id'], ['articles.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('context_conversations', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_context_conversations_article_id'), ['article_id'], unique=False)
        batch_op.create_index('ix_context_conversations_article_created', ['article_id', 'created_at'], unique=False)
        batch_op.create_index(batch_op.f('ix_context_conversations_updated_at'), ['updated_at'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('context_conversations', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_context_conversations_updated_at'))
        batch_op.drop_index('ix_context_conversations_article_created')
        batch_op.drop_index(batch_op.f('ix_context_conversations_article_id'))
    op.drop_table('context_conversations')
