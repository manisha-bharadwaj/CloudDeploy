"""add routing, health checks, and metrics tables

Revision ID: d4e7a9b2c1f8
Revises: c9a2f5e1d7b4
Create Date: 2026-12-24 01:12:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd4e7a9b2c1f8'
down_revision: Union[str, Sequence[str], None] = 'c9a2f5e1d7b4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('deployments', sa.Column('hostname', sa.String(length=255), nullable=True))
    op.add_column('deployments', sa.Column('url', sa.String(length=512), nullable=True))
    op.add_column(
        'deployments',
        sa.Column('routing_status', sa.String(length=32), server_default='inactive', nullable=False),
    )
    op.add_column(
        'deployments',
        sa.Column('rollback_from_deployment_id', sa.Uuid(), nullable=True),
    )
    op.create_index(op.f('ix_deployments_hostname'), 'deployments', ['hostname'], unique=False)
    op.create_foreign_key(
        'fk_deployments_rollback_from',
        'deployments',
        'deployments',
        ['rollback_from_deployment_id'],
        ['id'],
        ondelete='SET NULL',
    )

    op.create_table(
        'domains',
        sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('project_id', sa.Uuid(), nullable=False),
        sa.Column('environment_id', sa.Uuid(), nullable=False),
        sa.Column('active_deployment_id', sa.Uuid(), nullable=True),
        sa.Column('hostname', sa.String(length=255), nullable=False),
        sa.Column('url', sa.String(length=512), nullable=False),
        sa.Column('routing_status', sa.String(length=32), server_default='inactive', nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['active_deployment_id'], ['deployments.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['environment_id'], ['environments.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('project_id', 'environment_id', name='uq_domains_project_env'),
    )
    op.create_index(op.f('ix_domains_environment_id'), 'domains', ['environment_id'], unique=False)
    op.create_index(op.f('ix_domains_hostname'), 'domains', ['hostname'], unique=True)
    op.create_index(op.f('ix_domains_project_id'), 'domains', ['project_id'], unique=False)

    op.create_table(
        'health_checks',
        sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('deployment_id', sa.Uuid(), nullable=False),
        sa.Column('status', sa.String(length=32), nullable=False),
        sa.Column('http_status_code', sa.Integer(), nullable=True),
        sa.Column('response_time_ms', sa.Integer(), nullable=True),
        sa.Column('detail', sa.String(length=500), nullable=False),
        sa.Column('checked_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['deployment_id'], ['deployments.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_health_checks_checked_at'), 'health_checks', ['checked_at'], unique=False)
    op.create_index(op.f('ix_health_checks_deployment_id'), 'health_checks', ['deployment_id'], unique=False)

    op.create_table(
        'metric_samples',
        sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('deployment_id', sa.Uuid(), nullable=False),
        sa.Column('cpu_percent', sa.Float(), nullable=True),
        sa.Column('memory_usage_bytes', sa.BigInteger(), nullable=True),
        sa.Column('memory_limit_bytes', sa.BigInteger(), nullable=True),
        sa.Column('memory_percent', sa.Float(), nullable=True),
        sa.Column('pids', sa.Integer(), nullable=True),
        sa.Column('restart_count', sa.Integer(), server_default='0', nullable=False),
        sa.Column('collected_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['deployment_id'], ['deployments.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_metric_samples_collected_at'), 'metric_samples', ['collected_at'], unique=False)
    op.create_index(op.f('ix_metric_samples_deployment_id'), 'metric_samples', ['deployment_id'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f('ix_metric_samples_deployment_id'), table_name='metric_samples')
    op.drop_index(op.f('ix_metric_samples_collected_at'), table_name='metric_samples')
    op.drop_table('metric_samples')
    op.drop_index(op.f('ix_health_checks_deployment_id'), table_name='health_checks')
    op.drop_index(op.f('ix_health_checks_checked_at'), table_name='health_checks')
    op.drop_table('health_checks')
    op.drop_index(op.f('ix_domains_project_id'), table_name='domains')
    op.drop_index(op.f('ix_domains_hostname'), table_name='domains')
    op.drop_index(op.f('ix_domains_environment_id'), table_name='domains')
    op.drop_table('domains')
    op.drop_constraint('fk_deployments_rollback_from', 'deployments', type_='foreignkey')
    op.drop_index(op.f('ix_deployments_hostname'), table_name='deployments')
    op.drop_column('deployments', 'rollback_from_deployment_id')
    op.drop_column('deployments', 'routing_status')
    op.drop_column('deployments', 'url')
    op.drop_column('deployments', 'hostname')
