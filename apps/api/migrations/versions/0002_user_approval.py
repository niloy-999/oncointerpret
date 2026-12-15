"""User sign-up with administrator approval: status, organization, signup_reason, approved_at, approved_by.

Idempotent: a database created from the baseline of this release already has these columns (the baseline materialises the models).
"""
import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

COLUMNS = {
    "status": lambda: sa.Column("status", sa.String(16), nullable=False, server_default="ACTIVE"),
    "organization": lambda: sa.Column("organization", sa.String(200), nullable=True),
    "signup_reason": lambda: sa.Column("signup_reason", sa.Text(), nullable=True),
    "approved_at": lambda: sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
    "approved_by": lambda: sa.Column("approved_by", sa.Uuid(), sa.ForeignKey("users.id", name="fk_users_approved_by"), nullable=True),
}


def _existing() -> set[str]:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns("users")}


def upgrade() -> None:
    have = _existing()
    missing = [n for n in COLUMNS if n not in have]
    if missing:
        with op.batch_alter_table("users") as b:
            for n in missing:
                b.add_column(COLUMNS[n]())


def downgrade() -> None:
    have = _existing()
    with op.batch_alter_table("users") as b:
        for n in reversed(list(COLUMNS)):
            if n in have:
                b.drop_column(n)
