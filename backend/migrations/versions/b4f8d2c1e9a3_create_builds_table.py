"""create builds table

Revision ID: b4f8d2c1e9a3
Revises: 76ad7aac3017
Create Date: 2026-12-23 20:55:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b4f8d2c1e9a3'
down_revision: Union[str, Sequence[str], None] = '76ad7aac3017'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'builds',
        sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('project_id', sa.Uuid(), nullable=False),
        sa.Column('owner_id', sa.Uuid(), nullable=False),
        sa.Column('source_id', sa.String(length=64), nullable=False),
        sa.Column('source_storage_key', sa.String(length=255), nullable=False),
        sa.Column('source_filename', sa.String(length=255), nullable=False),
        sa.Column('source_size_bytes', sa.BigInteger(), nullable=False),
        sa.Column('dockerfile_path', sa.String(length=255), server_default='Dockerfile', nullable=False),
        sa.Column('status', sa.String(length=32), nullable=False),
        sa.Column('image_repository', sa.String(length=255), nullable=True),
        sa.Column('image_tag', sa.String(length=255), nullable=True),
        sa.Column('image_id', sa.String(length=255), nullable=True),
        sa.Column('image_digest', sa.String(length=255), nullable=True),
        sa.Column('duration_ms', sa.Integer(), nullable=True),
        sa.Column('log_output', sa.Text(), nullable=True),
        sa.Column('log_truncated', sa.Boolean(), server_default=sa.text('false'), nullable=False),
        sa.Column('error_summary', sa.String(length=1000), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['owner_id'], ['users.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_builds_owner_id'), 'builds', ['owner_id'], unique=False)
    op.create_index(op.f('ix_builds_project_id'), 'builds', ['project_id'], unique=False)
    op.create_index(op.f('ix_builds_source_id'), 'builds', ['source_id'], unique=True)
    op.create_index(op.f('ix_builds_status'), 'builds', ['status'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f('ix_builds_status'), table_name='builds')
    op.drop_index(op.f('ix_builds_source_id'), table_name='builds')
    op.drop_index(op.f('ix_builds_project_id'), table_name='builds')
    op.drop_index(op.f('ix_builds_owner_id'), table_name='builds')
    op.drop_table('builds')
