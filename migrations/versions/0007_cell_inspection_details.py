"""Add cell inspection data fields.

Revision ID: 0007_cell_inspection_details
Revises: 0006_qc_defect_details
"""
from alembic import op
import sqlalchemy as sa

revision = "0007_cell_inspection_details"
down_revision = "0006_qc_defect_details"
branch_labels = None
depends_on = None


def upgrade():
    columns = (
        ("cell_type", sa.String(80)),
        ("tabber", sa.String(80)),
        ("quantity", sa.Integer()),
        ("efficiency", sa.Float()),
        ("technology", sa.String(80)),
        ("country", sa.String(80)),
        ("grade", sa.String(40)),
        ("description", sa.Text()),
        ("operator_layup_1", sa.String(120)),
        ("operator_layup_2", sa.String(120)),
        ("operator_stringing_1", sa.String(120)),
        ("operator_stringing_2", sa.String(120)),
    )
    for name, column_type in columns:
        op.add_column("cell_identities", sa.Column(name, column_type, nullable=True))


def downgrade():
    for name in ("operator_stringing_2", "operator_stringing_1", "operator_layup_2", "operator_layup_1", "description", "grade", "country", "technology", "efficiency", "quantity", "tabber", "cell_type"):
        op.drop_column("cell_identities", name)
