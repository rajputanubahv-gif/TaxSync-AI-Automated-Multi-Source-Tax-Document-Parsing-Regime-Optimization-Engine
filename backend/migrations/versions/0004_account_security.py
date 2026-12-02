"""account security and e-mail: verified e-mail, session version (log out everywhere), e-mail settings,
sent-notification log (deadline reminders go out once), app address on upload jobs (link in "ready" e-mail)

Revision ID: 0004_acct
Revises: 0003_runs
Create Date: 2026-10-31
"""
import sqlalchemy as sa
from alembic import op

revision = "0004_acct"
down_revision = "0003_runs"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("users") as b:
        b.add_column(sa.Column("email_verified", sa.Boolean, nullable=False, server_default=sa.false()))
        b.add_column(sa.Column("session_version", sa.Integer, nullable=False, server_default="0"))
        b.add_column(sa.Column("login_alerts", sa.Boolean, nullable=False, server_default=sa.true()))
        b.add_column(sa.Column("notify_done", sa.Boolean, nullable=False, server_default=sa.true()))
        b.add_column(sa.Column("deadline_reminders", sa.Boolean, nullable=False, server_default=sa.true()))
    # accounts that exist already keep working: they count as verified
    op.execute(sa.text("UPDATE users SET email_verified = :t").bindparams(t=True))
    with op.batch_alter_table("jobs") as b:
        b.add_column(sa.Column("app_url", sa.String(200), nullable=True))
    op.create_table(
        "notifications",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.String(32), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),            # deadline
        sa.Column("key", sa.String(40), nullable=False),             # e.g. 2026-12-31
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "kind", "key", name="uq_notification_once"),
    )
    op.create_index("ix_notifications_user_id", "notifications", ["user_id"])


def downgrade():
    op.drop_table("notifications")
    with op.batch_alter_table("jobs") as b:
        b.drop_column("app_url")
    with op.batch_alter_table("users") as b:
        for c in ("deadline_reminders", "notify_done", "login_alerts", "session_version", "email_verified"):
            b.drop_column(c)
