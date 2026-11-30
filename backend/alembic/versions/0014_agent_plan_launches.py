"""agent_plans.launches: lanzamientos del plan por plan_id (SPEC-043 / T31.5)

Revision ID: 0014_agent_plan_launches
Revises: 0013_agent_plans
Create Date: 2026-11-30 18:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0014_agent_plan_launches'
down_revision: Union[str, Sequence[str], None] = '0013_agent_plans'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table('agent_plans', schema=None) as batch_op:
        batch_op.add_column(sa.Column('launches', sa.JSON(), server_default='[]', nullable=False))


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('agent_plans', schema=None) as batch_op:
        batch_op.drop_column('launches')
