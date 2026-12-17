"""Add item and planned completion to lots.

Revision ID: 0005_lot_item_planned_completion
Revises: 0004_job_order_classification
"""
from alembic import op
import sqlalchemy as sa

revision = "0005_lot_item_planned_completion"
down_revision = "0004_job_order_classification"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("lots", sa.Column("item", sa.String(160), nullable=True))
    op.add_column("lots", sa.Column("planned_completion", sa.DateTime(timezone=True), nullable=True))


def downgrade():
    op.drop_column("lots", "planned_completion")
    op.drop_column("lots", "item")
