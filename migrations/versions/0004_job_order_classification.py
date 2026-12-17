"""Add order classification fields to job orders.

Revision ID: 0004_job_order_classification
Revises: 0003_job_order_module_cell_info
"""
from alembic import op
import sqlalchemy as sa

revision = "0004_job_order_classification"
down_revision = "0003_job_order_module_cell_info"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("job_orders", sa.Column("order_type", sa.String(80), nullable=True))
    op.add_column("job_orders", sa.Column("item", sa.String(160), nullable=True))
    op.add_column("job_orders", sa.Column("product_spec", sa.Text(), nullable=True))
    op.add_column("job_orders", sa.Column("priority", sa.String(30), nullable=True))


def downgrade():
    op.drop_column("job_orders", "priority")
    op.drop_column("job_orders", "product_spec")
    op.drop_column("job_orders", "item")
    op.drop_column("job_orders", "order_type")
