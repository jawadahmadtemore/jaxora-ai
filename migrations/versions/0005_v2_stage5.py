"""V2 Stage 5 (2.0.0): auth hardening + optional pgvector.

- web_users: email_verified, google_sub, MFA columns
- email_tokens table (verification / password reset, hashed)
- oauth_states.user_id nullable (Google login before user is known)
- pgvector: only when PGVECTOR_ENABLED=true AND running on PostgreSQL
  with the pgvector extension available. Adds document_chunks.embedding_vec
  vector(EMBEDDING_DIMENSIONS) + ivfflat index. JSON cosine search stays
  the default; this column is an optimization path (see docs). Guarded so
  SQLite / Render free / Termux migrations are unaffected.
"""
import os

import sqlalchemy as sa
from alembic import op

revision = "0005_v2_stage5"
down_revision = "0004_v2_stage4"
branch_labels = None
depends_on = None


def _pgvector_wanted(bind) -> bool:
    return (bind.dialect.name == "postgresql"
            and os.environ.get("PGVECTOR_ENABLED", "").lower() in ("1", "true", "yes"))


def upgrade():
    op.add_column("web_users", sa.Column(
        "email_verified", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("web_users", sa.Column("google_sub", sa.String(64), index=True))
    op.add_column("web_users", sa.Column(
        "mfa_enabled", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("web_users", sa.Column("mfa_secret_enc", sa.Text()))
    op.add_column("web_users", sa.Column(
        "mfa_recovery_hashes", sa.Text(), nullable=False, server_default=""))
    op.create_table("email_tokens",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("user_id", sa.Integer,
                  sa.ForeignKey("web_users.id", ondelete="CASCADE"),
                  nullable=False, index=True),
        sa.Column("purpose", sa.String(32), nullable=False, index=True),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True, index=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    with op.batch_alter_table("oauth_states") as batch:
        batch.alter_column("user_id", existing_type=sa.Integer(), nullable=True)

    bind = op.get_bind()
    if _pgvector_wanted(bind):
        dims = int(os.environ.get("EMBEDDING_DIMENSIONS", "1536"))
        # Extension must exist/be installable by the DB user; if this
        # fails the migration fails loudly (honest) — install pgvector
        # on the server first, or unset PGVECTOR_ENABLED.
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")
        op.execute(
            f"ALTER TABLE document_chunks ADD COLUMN IF NOT EXISTS "
            f"embedding_vec vector({dims})")
        op.execute(
            "CREATE INDEX IF NOT EXISTS ix_document_chunks_embedding_vec "
            "ON document_chunks USING ivfflat (embedding_vec vector_cosine_ops) "
            "WITH (lists = 100)")


def downgrade():
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP INDEX IF EXISTS ix_document_chunks_embedding_vec")
        op.execute("ALTER TABLE document_chunks DROP COLUMN IF EXISTS embedding_vec")
    with op.batch_alter_table("oauth_states") as batch:
        batch.alter_column("user_id", existing_type=sa.Integer(), nullable=False)
    op.drop_table("email_tokens")
    for col in ("mfa_recovery_hashes", "mfa_secret_enc", "mfa_enabled",
                "google_sub", "email_verified"):
        op.drop_column("web_users", col)
