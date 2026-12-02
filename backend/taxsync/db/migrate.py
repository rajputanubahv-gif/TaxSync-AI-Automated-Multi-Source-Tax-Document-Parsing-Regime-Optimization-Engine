"""Bring the database to the newest schema at start-up (alembic upgrade head).

A database from the first version (tables but no alembic history, no users) cannot be upgraded in place:
a SQLite file is moved aside as taxsync_v1_backup_<time>.db and a fresh one is created; on PostgreSQL
the start-up stops with instructions instead of touching data.
"""
import logging
import time
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect

import config
from taxsync.db.session import engine

log = logging.getLogger("taxsync.db")
BACKEND = Path(__file__).resolve().parents[2]


def run_migrations():
    insp = inspect(engine)
    tables = set(insp.get_table_names())
    if "cases" in tables and "alembic_version" not in tables:
        if engine.dialect.name == "sqlite":
            db = Path(engine.url.database)
            engine.dispose()
            backup = db.with_name(f"taxsync_v1_backup_{time.strftime('%Y%m%d_%H%M%S')}.db")
            db.rename(backup)
            for extra in (db.with_name(db.name + "-wal"), db.with_name(db.name + "-shm")):
                extra.unlink(missing_ok=True)
            log.warning("old v1 database moved to %s - starting with a fresh v2 database", backup.name)
        else:
            raise RuntimeError("This PostgreSQL database has the old v1 tables. Back it up, drop the tables "
                               "cases/documents, then start again.")
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "migrations"))
    command.upgrade(cfg, "head")
    log.info("database schema up to date (%s)", engine.dialect.name)
