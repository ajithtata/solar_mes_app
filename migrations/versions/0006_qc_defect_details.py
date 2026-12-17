"""Add quality defect tracking details.

Revision ID: 0006_qc_defect_details
Revises: 0005_lot_item_planned_completion
"""
from alembic import op
import sqlalchemy as sa

revision = "0006_qc_defect_details"
down_revision = "0005_lot_item_planned_completion"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("nonconformances", sa.Column("nc_number", sa.String(60), nullable=True))
    op.add_column("nonconformances", sa.Column("grade", sa.String(40), nullable=True))
    op.add_column("nonconformances", sa.Column("location", sa.String(120), nullable=True))
    op.add_column("nonconformances", sa.Column("line", sa.String(80), nullable=True))
    op.add_column("nonconformances", sa.Column("remarks", sa.Text(), nullable=True))
    op.create_index("ix_nonconformances_nc_number", "nonconformances", ["nc_number"], unique=True)


def downgrade():
    op.drop_index("ix_nonconformances_nc_number", table_name="nonconformances")
    op.drop_column("nonconformances", "remarks")
    op.drop_column("nonconformances", "line")
    op.drop_column("nonconformances", "location")
    op.drop_column("nonconformances", "grade")
    op.drop_column("nonconformances", "nc_number")
