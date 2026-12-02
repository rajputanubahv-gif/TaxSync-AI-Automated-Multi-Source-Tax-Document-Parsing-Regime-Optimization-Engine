"""2-step login (TOTP), DPDP consent records, corrections kept as training samples

Revision ID: 0002_spt
Revises: 0001_v2
Create Date: 2026-10-30
"""
import sqlalchemy as sa
from alembic import op

revision = "0002_spt"
down_revision = "0001_v2"
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)


def upgrade():
    with op.batch_alter_table("users") as b:                    # batch mode: SQLite cannot ALTER freely
        b.add_column(sa.Column("totp_secret", sa.Text))         # encrypted
        b.add_column(sa.Column("totp_enabled", sa.Boolean, nullable=False, server_default=sa.false()))
        b.add_column(sa.Column("totp_last_step", sa.Integer))   # blocks re-use of the same 6-digit code
        b.add_column(sa.Column("recovery_codes", sa.Text))      # encrypted list of HMAC hashes

    op.create_table(
        "consents",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.String(32), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("purpose", sa.String(40), nullable=False),
        sa.Column("granted", sa.Boolean, nullable=False),
        sa.Column("notice_version", sa.String(20), nullable=False),
        sa.Column("at", TS, nullable=False),
    )
    op.create_index("ix_consents_user_id", "consents", ["user_id"])

    op.create_table(
        "corrections",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("user_id", sa.String(32), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("case_id", sa.String(32), nullable=False),
        sa.Column("document_id", sa.String(32), nullable=False),
        sa.Column("doc_type", sa.String(20), nullable=False),
        sa.Column("field", sa.String(40), nullable=False),
        sa.Column("model_conf", sa.Float),
        sa.Column("source", sa.String(20)),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("sample", sa.Text),                            # encrypted training sample (words, boxes, labels)
    )
    op.create_index("ix_corrections_user_id", "corrections", ["user_id"])
    op.create_index("ix_corrections_field", "corrections", ["field"])
    op.create_index("ix_corrections_created_at", "corrections", ["created_at"])


def downgrade():
    op.drop_table("corrections")
    op.drop_table("consents")
    with op.batch_alter_table("users") as b:
        for c in ("recovery_codes", "totp_last_step", "totp_enabled", "totp_secret"):
            b.drop_column(c)
