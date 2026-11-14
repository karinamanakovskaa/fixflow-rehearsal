"""`reset-demo` (SEED-05): wipe the LOCAL demo database and uploads, then seed again.

DESTRUCTIVE. Guarded twice: the CLI requires `--yes`, and this module refuses any
database whose host is not this machine or the compose service `db`, so a reset can
never reach a shared or production database by accident.
"""

import shutil

from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.seeding import run_seed
from app.services.files import upload_root

# Hosts that can only be the developer's own database. `None` = local Unix socket.
LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1", "db"})


class NotLocalDatabaseError(RuntimeError):
    pass


def is_local_database(url: str) -> bool:
    host = make_url(url).host
    return host is None or host in LOCAL_HOSTS


def reset_demo(db: Session, database_url: str) -> dict[str, int]:
    """Truncate every table (except the migration version), delete uploaded files, seed."""
    if not is_local_database(database_url):
        raise NotLocalDatabaseError(
            f"refusing to reset a non-local database (host {make_url(database_url).host!r})"
        )
    tables = db.scalars(
        text(
            "SELECT tablename FROM pg_tables "
            "WHERE schemaname = 'public' AND tablename <> 'alembic_version' ORDER BY tablename"
        )
    ).all()
    if tables:
        names = ", ".join(f'"{t}"' for t in tables)  # names come from pg_tables
        db.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))
    db.commit()
    db.expunge_all()  # forget objects of the old data (sessions keep them after commit)
    root = upload_root()
    if root.is_dir():
        for child in root.iterdir():
            if child.is_dir():
                shutil.rmtree(child)
            else:
                child.unlink()
    return run_seed(db)
