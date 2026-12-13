"""V2 Stage 4: integrations, WhatsApp messages, billing, developer
webhooks, API key scopes. SQLite + PostgreSQL compatible."""
import sqlalchemy as sa
from alembic import op

revision = "0004_v2_stage4"
down_revision = "0003_v2_stage2"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("api_keys", sa.Column(
        "scopes", sa.String(200), nullable=False, server_default=""))
    op.create_table("integrations",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("web_users.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("provider", sa.String(32), nullable=False, index=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="connected"),
        sa.Column("account_email", sa.String(320)),
        sa.Column("scopes", sa.Text, nullable=False, server_default=""),
        sa.Column("access_token_enc", sa.Text),
        sa.Column("refresh_token_enc", sa.Text),
        sa.Column("token_expires_at", sa.DateTime(timezone=True)),
        sa.Column("metadata_json", sa.Text, nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "provider"))
    op.create_table("oauth_states",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("web_users.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("provider", sa.String(32), nullable=False, index=True),
        sa.Column("state_hash", sa.String(64), nullable=False, unique=True, index=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    op.create_table("whatsapp_messages",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("wa_message_id", sa.String(128), nullable=False, unique=True, index=True),
        sa.Column("from_number", sa.String(32), nullable=False, index=True),
        sa.Column("contact_name", sa.String(128)),
        sa.Column("message_type", sa.String(32), nullable=False, server_default="text"),
        sa.Column("body", sa.Text),
        sa.Column("replied", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, index=True))
    op.create_table("subscriptions",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("web_users.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("provider", sa.String(32), nullable=False, server_default="stripe"),
        sa.Column("customer_id", sa.String(128), index=True),
        sa.Column("subscription_id", sa.String(128), index=True),
        sa.Column("plan", sa.String(16), nullable=False, server_default="free"),
        sa.Column("status", sa.String(32), nullable=False, server_default="inactive"),
        sa.Column("current_period_end", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "provider"))
    op.create_table("invoices",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("web_users.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("provider", sa.String(32), nullable=False, server_default="stripe"),
        sa.Column("provider_invoice_id", sa.String(128), nullable=False, unique=True, index=True),
        sa.Column("amount_cents", sa.Integer, nullable=False, server_default="0"),
        sa.Column("currency", sa.String(8), nullable=False, server_default="usd"),
        sa.Column("status", sa.String(32), nullable=False, server_default="open"),
        sa.Column("hosted_url", sa.Text),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, index=True))
    op.create_table("billing_events",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("provider", sa.String(32), nullable=False, server_default="stripe"),
        sa.Column("event_id", sa.String(128), nullable=False, unique=True, index=True),
        sa.Column("event_type", sa.String(80), nullable=False, index=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    op.create_table("user_webhooks",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("web_users.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("url", sa.Text, nullable=False),
        sa.Column("events", sa.Text, nullable=False, server_default=""),
        sa.Column("secret_hash", sa.String(64), nullable=False),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    op.create_table("webhook_deliveries",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("webhook_id", sa.Integer, sa.ForeignKey("user_webhooks.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("web_users.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("event", sa.String(64), nullable=False, index=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="pending"),
        sa.Column("attempts", sa.Integer, nullable=False, server_default="0"),
        sa.Column("response_code", sa.Integer),
        sa.Column("error", sa.Text),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, index=True))


def downgrade():
    for table in ("webhook_deliveries", "user_webhooks", "billing_events",
                  "invoices", "subscriptions", "whatsapp_messages",
                  "oauth_states", "integrations"):
        op.drop_table(table)
    op.drop_column("api_keys", "scopes")
