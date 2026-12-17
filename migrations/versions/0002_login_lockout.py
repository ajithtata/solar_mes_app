"""Track failed logins and temporary account lockout.

Revision ID: 0002_login_lockout
Revises: 0001_initial
"""
from alembic import op
import sqlalchemy as sa

revision = "0002_login_lockout"
down_revision = "0001_initial"
branch_labels = None
depends_on = None

def upgrade():
    columns={column["name"] for column in sa.inspect(op.get_bind()).get_columns("users")}
    if "failed_login_attempts" not in columns:
        op.add_column("users", sa.Column("failed_login_attempts", sa.Integer(), nullable=False, server_default="0"))
    if "locked_until" not in columns:
        op.add_column("users", sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True))

def downgrade():
    with op.batch_alter_table("users") as batch:
        batch.drop_column("locked_until")
        batch.drop_column("failed_login_attempts")
