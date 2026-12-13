"""V2 Stage 2: RAG documents/chunks, semantic memory embedding,
agent runs/steps, approval requests. SQLite + PostgreSQL compatible."""
import sqlalchemy as sa
from alembic import op

revision = "0003_v2_stage2"
down_revision = "0002_v2_stage1"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("web_memories", sa.Column("embedding", sa.Text, nullable=True))
    op.create_table("documents",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("web_users.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("filename", sa.String(300), nullable=False),
        sa.Column("content_type", sa.String(128)),
        sa.Column("size_bytes", sa.Integer, nullable=False, server_default="0"),
        sa.Column("status", sa.String(32), nullable=False, server_default="ready"),
        sa.Column("chunk_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, index=True))
    op.create_table("document_chunks",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("document_id", sa.Integer, sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("web_users.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("chunk_index", sa.Integer, nullable=False),
        sa.Column("text", sa.Text, nullable=False),
        sa.Column("embedding", sa.Text),
        sa.Column("token_estimate", sa.Integer, nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    op.create_table("agent_runs",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("web_users.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("agent", sa.String(32), nullable=False, index=True),
        sa.Column("task", sa.Text, nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="running"),
        sa.Column("model", sa.String(64)),
        sa.Column("output", sa.Text),
        sa.Column("input_tokens", sa.Integer, nullable=False, server_default="0"),
        sa.Column("output_tokens", sa.Integer, nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, index=True),
        sa.Column("finished_at", sa.DateTime(timezone=True)))
    op.create_table("agent_steps",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("run_id", sa.Integer, sa.ForeignKey("agent_runs.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("web_users.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("step_index", sa.Integer, nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("name", sa.String(64), nullable=False, server_default=""),
        sa.Column("status", sa.String(32), nullable=False, server_default="ok"),
        sa.Column("input", sa.Text),
        sa.Column("output", sa.Text),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    op.create_table("approval_requests",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("web_users.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("run_id", sa.Integer, sa.ForeignKey("agent_runs.id", ondelete="SET NULL"), index=True),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("arguments", sa.Text, nullable=False, server_default="{}"),
        sa.Column("status", sa.String(32), nullable=False, server_default="pending", index=True),
        sa.Column("result", sa.Text),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, index=True),
        sa.Column("decided_at", sa.DateTime(timezone=True)))


def downgrade():
    for table in ("approval_requests", "agent_steps", "agent_runs",
                  "document_chunks", "documents"):
        op.drop_table(table)
    op.drop_column("web_memories", "embedding")
