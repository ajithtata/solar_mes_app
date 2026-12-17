"""Add module and cell batch details to job orders.

Revision ID: 0003_job_order_module_cell_info
Revises: 0002_login_lockout
"""
from alembic import op
import sqlalchemy as sa

revision = "0003_job_order_module_cell_info"
down_revision = "0002_login_lockout"
branch_labels = None
depends_on = None

def upgrade():
    op.add_column("job_orders", sa.Column("module_type", sa.String(100), nullable=True))
    op.add_column("job_orders", sa.Column("module_wattage", sa.Float(), nullable=True))
    op.add_column("job_orders", sa.Column("module_country", sa.String(80), nullable=True))
    op.add_column("job_orders", sa.Column("module_bus_bar", sa.String(40), nullable=True))
    op.add_column("job_orders", sa.Column("module_description", sa.Text(), nullable=True))
    op.create_table(
        "job_order_cell_batches",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(36), nullable=True),
        sa.Column("updated_by", sa.String(36), nullable=True),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("job_order_id", sa.String(36), sa.ForeignKey("job_orders.id", ondelete="CASCADE"), nullable=False),
        sa.Column("batch_number", sa.String(100), nullable=False),
        sa.Column("part_number", sa.String(80)),
        sa.Column("quantity", sa.Integer()),
        sa.Column("wattage", sa.Float()),
        sa.Column("efficiency", sa.Float()),
        sa.Column("technology", sa.String(80)),
        sa.Column("country", sa.String(80)),
        sa.Column("grade", sa.String(40)),
        sa.Column("description", sa.Text()),
    )

def downgrade():
    op.drop_table("job_order_cell_batches")
    for column in ("module_description", "module_bus_bar", "module_country", "module_wattage", "module_type"):
        op.drop_column("job_orders", column)
