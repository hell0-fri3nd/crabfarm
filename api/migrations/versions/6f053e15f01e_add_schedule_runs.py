"""add schedule runs

Revision ID: 6f053e15f01e
Revises: e5a18c3f7b60
Create Date: 2026-12-22 00:47:07.338191

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = '6f053e15f01e'
down_revision: Union[str, Sequence[str], None] = 'e5a18c3f7b60'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SCHEMA = 'devices'
RUN_STATUS = sa.Enum(
    'sending', 'sent', 'feeder_offline', 'no_active_cages', 'failed',
    name='schedule_run_status',
    schema=SCHEMA,
)


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'schedule_runs',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('schedule_id', sa.Uuid(), nullable=False),
        sa.Column('run_date', sa.Date(), nullable=False),
        sa.Column('status', RUN_STATUS, nullable=False),
        sa.Column('command', sa.String(length=120), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(
            ['schedule_id'],
            [f'{SCHEMA}.schedules.id'],
            name=op.f('fk_schedule_runs_schedule_id_schedules'),
            ondelete='CASCADE',
        ),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_schedule_runs')),
        sa.UniqueConstraint('schedule_id', 'run_date', name=op.f('uq_schedule_runs_schedule_id')),
        schema=SCHEMA,
    )
    op.create_index(op.f('ix_devices_schedule_runs_schedule_id'), 'schedule_runs', ['schedule_id'], schema=SCHEMA)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f('ix_devices_schedule_runs_schedule_id'), table_name='schedule_runs', schema=SCHEMA)
    op.drop_table('schedule_runs', schema=SCHEMA)
    op.execute(f'DROP TYPE IF EXISTS {SCHEMA}.schedule_run_status')
