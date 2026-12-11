"""Baseline schema (all tables) + append-only audit log trigger on PostgreSQL.

NOTE: this baseline materialises the models via metadata.create_all so it is guaranteed to match them at the time of the first release.
Once a database exists in production, NEVER edit models without adding a new explicit revision (alembic revision --autogenerate),
and replace this body with frozen explicit DDL (see docs/database-design.md, "Migration policy").
"""
from alembic import op

from app.models import Base

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)
    if bind.dialect.name == "postgresql":
        op.execute("""
            CREATE OR REPLACE FUNCTION audit_events_immutable() RETURNS trigger AS $$
            BEGIN RAISE EXCEPTION 'audit_events is append-only'; END;
            $$ LANGUAGE plpgsql;
        """)
        op.execute("CREATE TRIGGER audit_events_no_change BEFORE UPDATE OR DELETE ON audit_events FOR EACH ROW EXECUTE FUNCTION audit_events_immutable();")


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS audit_events_no_change ON audit_events;")
        op.execute("DROP FUNCTION IF EXISTS audit_events_immutable();")
    Base.metadata.drop_all(bind=bind)
