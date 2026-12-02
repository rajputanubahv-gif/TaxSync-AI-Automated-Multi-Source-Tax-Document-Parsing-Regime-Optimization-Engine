"""Copy everything from the SQLite file (taxsync.db) into a new, EMPTY PostgreSQL database.

    1. put DATABASE_URL=postgresql+psycopg2://taxsync:PASSWORD@localhost:5432/taxsync in backend\\.env
    2. python scripts/copy_sqlite_to_postgres.py                  (reads taxsync.db next to app.py)
       python scripts/copy_sqlite_to_postgres.py --from D:\\old\\taxsync.db

Accounts, consents, 2-step login, cases, documents, corrections and monitoring rows are copied as they are
(still encrypted - the same ENCRYPTION_KEY in .env reads them). Uploaded files stay in the uploads folder.
The SQLite file is only read, never changed. Stops if the PostgreSQL database already has accounts.
"""
import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import config  # noqa: E402
from sqlalchemy import MetaData, create_engine, func, select, text  # noqa: E402

from taxsync.db.migrate import run_migrations  # noqa: E402
from taxsync.db.models import Base  # noqa: E402
from taxsync.db.session import engine as dst  # noqa: E402


def _fix(v):
    # SQLite keeps times without a zone (they are UTC); PostgreSQL would read them as local time
    return v.replace(tzinfo=timezone.utc) if isinstance(v, datetime) and v.tzinfo is None else v


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--from", dest="src", default=str(ROOT / "taxsync.db"), help="the SQLite file")
    a = ap.parse_args()
    if dst.dialect.name != "postgresql":
        sys.exit("DATABASE_URL in .env does not point to PostgreSQL yet - set it first (see the top of this file)")
    if not Path(a.src).exists():
        sys.exit(f"SQLite file not found: {a.src}")

    run_migrations()                                          # creates every table in PostgreSQL
    src = create_engine(f"sqlite:///{Path(a.src).as_posix()}")
    s_meta, d_meta = MetaData(), MetaData()
    s_meta.reflect(bind=src)                                  # raw tables: encrypted values copied untouched
    d_meta.reflect(bind=dst)
    with dst.connect() as c:
        if c.execute(select(func.count()).select_from(d_meta.tables["users"])).scalar():
            sys.exit("the PostgreSQL database already has accounts - use an empty database")

    total = 0
    with src.connect() as sc, dst.begin() as dc:
        for t in Base.metadata.sorted_tables:                # parents before children (foreign keys)
            if t.name not in s_meta.tables:
                continue
            st, dt = s_meta.tables[t.name], d_meta.tables[t.name]
            cols = [col.name for col in st.columns if col.name in dt.columns]
            rows = [{k: _fix(v) for k, v in zip(cols, r)} for r in sc.execute(select(*[st.c[k] for k in cols]))]
            for i in range(0, len(rows), 500):
                dc.execute(dt.insert(), rows[i:i + 500])
            if "id" in dt.columns and str(dt.c.id.type).upper().startswith(("INTEGER", "BIGINT")) and rows:
                dc.execute(text(f"SELECT setval(pg_get_serial_sequence('{t.name}', 'id'), "
                                f"(SELECT MAX(id) FROM {t.name}))"))   # new rows continue after the copied ids
            print(f"  {t.name:<14} {len(rows):>6} row(s)")
            total += len(rows)
    print(f"done: {total} row(s) copied from {a.src} to PostgreSQL ({dst.url.render_as_string(hide_password=True)})")


if __name__ == "__main__":
    main()
