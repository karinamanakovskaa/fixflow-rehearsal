"""Demo seed (SEED-01..04): reference data from `app/seed_data.py` plus generated requests.

`run_seed(db)` loads everything in one transaction and is safe to repeat: every row has a
deterministic uuid5 id and is inserted with ON CONFLICT DO NOTHING (or skipped when it
already exists), so a second run changes nothing.
"""

from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.seeding.base import SeedRefs, seed_reference_data, seed_uuid
from app.seeding.notifications import seed_notifications
from app.seeding.requests import seed_requests

__all__ = ["SeedRefs", "run_seed", "seed_uuid"]


def run_seed(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Load the whole demo data set and commit. Returns row counts for the CLI output.

    `now` (aware) lets tests pin the moment the relative demo dates are computed from.
    """
    refs, counts = seed_reference_data(db)
    counts.update(seed_requests(db, refs, now=now))
    counts["notifications_created"] = seed_notifications(db, refs, now or datetime.now(UTC))
    db.commit()
    return counts
