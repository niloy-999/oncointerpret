"""Durable file copies in the database (table stored_blobs). Idempotent: new databases already get it from the baseline."""
import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if "stored_blobs" not in sa.inspect(op.get_bind()).get_table_names():
        op.create_table("stored_blobs", sa.Column("key", sa.String(255), primary_key=True), sa.Column("data", sa.LargeBinary(), nullable=False),
                        sa.Column("size_bytes", sa.BigInteger(), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))


def downgrade() -> None:
    if "stored_blobs" in sa.inspect(op.get_bind()).get_table_names():
        op.drop_table("stored_blobs")
