"""`reset-demo` (SEED-05): destructive, so it needs --yes and refuses non-local databases.

The CLI entry point is only called for the refusals (they return before any connection);
the reset itself runs on the test database through `reset_demo()`.
"""

from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import cli
from app.core.config import get_settings
from app.models import ServiceRequest
from app.seeding import run_seed, seed_uuid
from app.seeding.reset import NotLocalDatabaseError, is_local_database, reset_demo
from tests.conftest import _test_database_url

REMOTE_URL = "postgresql+psycopg://fixflow:secret@db.example.com:5432/fixflow"


def _requests(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(ServiceRequest)) or 0


def test_reset_without_yes_is_refused(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def never(*_: object, **__: object) -> None:
        raise AssertionError("must not open a database session")

    monkeypatch.setattr(cli, "get_sessionmaker", never)
    assert cli.main(["reset-demo"]) == 2
    assert "--yes" in capsys.readouterr().out


def test_reset_of_a_remote_database_is_refused(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def never(*_: object, **__: object) -> None:
        raise AssertionError("must not open a database session")

    monkeypatch.setattr(get_settings(), "database_url", REMOTE_URL)
    monkeypatch.setattr(cli, "get_sessionmaker", never)
    assert cli.main(["reset-demo", "--yes"]) == 2
    assert "not local" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("url", "local"),
    [
        ("postgresql+psycopg://u:p@localhost:5432/fixflow", True),
        ("postgresql+psycopg://u:p@127.0.0.1/fixflow", True),
        ("postgresql+psycopg://u:p@db:5432/fixflow", True),
        ("postgresql+psycopg:///fixflow", True),
        (REMOTE_URL, False),
        ("postgresql+psycopg://u:p@10.0.0.5/fixflow", False),
    ],
)
def test_only_local_hosts_count_as_local(url: str, local: bool) -> None:
    assert is_local_database(url) is local


def test_reset_function_refuses_remote_and_keeps_data(db: Session) -> None:
    run_seed(db)
    before = _requests(db)
    with pytest.raises(NotLocalDatabaseError):
        reset_demo(db, REMOTE_URL)
    assert _requests(db) == before > 0


def test_reset_wipes_changes_and_uploads_then_seeds_again(db: Session, upload_dir: Path) -> None:
    run_seed(db)
    req = db.get(ServiceRequest, seed_uuid("request", "video-triaged"))
    assert req is not None
    req.title = "Changed during a demo rehearsal"
    stray = upload_dir / "stray.txt"
    stray.write_text("left over from the last demo")
    db.commit()
    seeded_files = sum(1 for p in upload_dir.rglob("*.png"))

    counts = reset_demo(db, _test_database_url())

    db.expire_all()
    fresh = db.get(ServiceRequest, seed_uuid("request", "video-triaged"))
    assert fresh is not None and fresh.title == "Sockets in the meeting room have no power"
    assert not stray.exists()
    assert sum(1 for p in upload_dir.rglob("*.png")) == seeded_files
    assert counts["requests_created"] >= 50  # everything was recreated, nothing skipped
