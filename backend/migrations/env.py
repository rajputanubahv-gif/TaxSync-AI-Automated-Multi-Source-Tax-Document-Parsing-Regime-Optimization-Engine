"""Alembic environment: the database URL and the table definitions come from the app itself."""
import sys
from pathlib import Path

from alembic import context

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import config                                   # noqa: E402
from taxsync.db.models import Base              # noqa: E402
from taxsync.db.session import engine           # noqa: E402

target_metadata = Base.metadata


def run_offline():
    context.configure(url=config.DATABASE_URL, target_metadata=target_metadata, literal_binds=True,
                      render_as_batch=config.DATABASE_URL.startswith("sqlite"))
    with context.begin_transaction():
        context.run_migrations()


def run_online():
    with engine.connect() as conn:
        context.configure(connection=conn, target_metadata=target_metadata,
                          render_as_batch=conn.dialect.name == "sqlite")
        with context.begin_transaction():
            context.run_migrations()


run_offline() if context.is_offline_mode() else run_online()
