"""model monitoring: one anonymous row per document read (no user, no values - only how the models did)

Revision ID: 0003_runs
Revises: 0002_spt
Create Date: 2026-10-30
"""
import sqlalchemy as sa
from alembic import op

revision = "0003_runs"
down_revision = "0002_spt"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "model_runs",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("kind", sa.String(12), nullable=False),               # upload / reprocess
        sa.Column("doc_type", sa.String(20), nullable=False),
        sa.Column("doctype_conf", sa.Float),
        sa.Column("doctype_source", sa.String(30)),
        sa.Column("doctype_uncertain", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("seconds", sa.Float),
        sa.Column("pages", sa.Integer),
        sa.Column("words", sa.Integer),
        sa.Column("fields_found", sa.Integer),
        sa.Column("fields_layout", sa.Integer),                          # found by LayoutLMv3 (alone or with spaCy)
        sa.Column("fields_spacy_only", sa.Integer),
        sa.Column("fields_agreed", sa.Integer),                          # both models gave the same value
        sa.Column("layout_conf_mean", sa.Float),
        sa.Column("low_conf_fields", sa.Integer),
        sa.Column("review_flags", sa.Integer),
        sa.Column("partb_checks_ok", sa.Integer),
        sa.Column("partb_checks_total", sa.Integer),
        sa.Column("partb_read_from", sa.String(40)),
        sa.Column("failed", sa.Boolean, nullable=False, server_default=sa.false()),
    )
    op.create_index("ix_model_runs_created_at", "model_runs", ["created_at"])


def downgrade():
    op.drop_table("model_runs")
