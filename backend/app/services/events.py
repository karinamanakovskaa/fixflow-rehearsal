"""Live updates across API workers (API-06, SEC-07).

Publishing: `publish()` runs `pg_notify('fixflow_events', <json>)` inside the caller's
transaction. PostgreSQL delivers a notification only when that transaction COMMITs, so
a change that is rolled back never produces an event, and an event never arrives before
the data it announces is visible.

Receiving: every API worker process runs one `EventBroker`: a daemon thread with its own
autocommit connection that LISTENs on the channel and hands each event to the asyncio
queues of the SSE streams open in this process. Two workers = two listeners, and both get
every event from PostgreSQL, whichever worker made the change.

Events are small hints ("request X changed", "you have a new notification"); clients
refetch the canonical state through the normal endpoints. The in-memory queues only carry
these hints; correctness never depends on them (a client that reconnects refetches).
"""

import asyncio
import contextlib
import json
import logging
import threading
import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import lru_cache
from typing import Any

import psycopg
from sqlalchemy import func, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import OrganizationMembership, ServiceRequest, TechnicianProfile
from app.services.request_access import active_assignment

CHANNEL = "fixflow_events"
logger = logging.getLogger("fixflow.events")

# --- publishing ------------------------------------------------------------------------------


def publish(
    db: Session,
    organization_id: uuid.UUID,
    event_type: str,
    *,
    request_id: uuid.UUID | None = None,
    recipient_user_id: uuid.UUID | None = None,
    audience: Iterable[uuid.UUID] = (),
    staff: bool = True,
    data: dict[str, Any] | None = None,
) -> None:
    """Queue an event; it is sent by PostgreSQL when the current transaction commits.

    Who receives it (checked again by every stream, see `visible_to`):
    - `recipient_user_id` set: only that user (notifications);
    - otherwise dispatchers/admins of the org when `staff` is true, plus the users in
      `audience` (e.g. the customer and the assigned technician of a request).
    """
    event = {
        "id": str(uuid.uuid4()),
        "type": event_type,
        "org_id": str(organization_id),
        "request_id": str(request_id) if request_id else None,
        "recipient_user_id": str(recipient_user_id) if recipient_user_id else None,
        "audience": sorted({str(u) for u in audience}),
        "staff": staff,
        "data": data or {},
        "at": datetime.now(UTC).isoformat(),
    }
    db.execute(select(func.pg_notify(CHANNEL, json.dumps(event, separators=(",", ":")))))


def request_audience(db: Session, request: ServiceRequest) -> list[uuid.UUID]:
    """Non-staff users who see `request`: its customer and its assigned technician."""
    users: list[uuid.UUID] = []
    if request.customer_membership_id is not None:
        customer = db.scalar(
            select(OrganizationMembership.user_id).where(
                OrganizationMembership.id == request.customer_membership_id
            )
        )
        if customer is not None:
            users.append(customer)
    technician = technician_user_of_request(db, request)
    if technician is not None:
        users.append(technician)
    return users


def technician_user_of_request(db: Session, request: ServiceRequest) -> uuid.UUID | None:
    assignment = active_assignment(db, request)
    if assignment is None:
        return None
    return technician_user_id(db, assignment.technician_id)


def technician_user_id(db: Session, technician_id: uuid.UUID) -> uuid.UUID | None:
    return db.scalar(
        select(OrganizationMembership.user_id)
        .join(TechnicianProfile, TechnicianProfile.membership_id == OrganizationMembership.id)
        .where(TechnicianProfile.id == technician_id)
    )


def request_changed(db: Session, request: ServiceRequest, action: str) -> None:
    """Status, assignment or estimate of a request changed."""
    publish(
        db,
        request.organization_id,
        "request.changed",
        request_id=request.id,
        audience=request_audience(db, request),
        data={"action": action, "status": request.status},
    )


def visible_to(event: dict[str, Any], user_id: uuid.UUID, is_staff: bool) -> bool:
    recipient = event.get("recipient_user_id")
    if recipient:
        return recipient == str(user_id)
    if is_staff and event.get("staff", True):
        return True
    return str(user_id) in event.get("audience", [])


# --- receiving -------------------------------------------------------------------------------


@dataclass(eq=False)
class Subscription:
    org_id: str
    loop: asyncio.AbstractEventLoop
    queue: asyncio.Queue[dict[str, Any]] = field(default_factory=lambda: asyncio.Queue(maxsize=500))
    # Set when events had to be dropped: the stream tells the client to refetch everything.
    overflowed: bool = False


def _psycopg_dsn(database_url: str) -> str:
    """SQLAlchemy URL (`postgresql+psycopg://...`) -> libpq connection string."""
    return make_url(database_url).set(drivername="postgresql").render_as_string(hide_password=False)


class EventBroker:
    """One LISTEN connection per process, fanning events out to the open streams."""

    def __init__(self, database_url: str, *, poll_seconds: float = 1.0) -> None:
        self._dsn = _psycopg_dsn(database_url)
        self._poll = poll_seconds
        self._subs: set[Subscription] = set()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self.listening = threading.Event()

    # -- lifecycle --

    def start(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, name="event-broker", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        thread = self._thread
        if thread is not None:
            thread.join(timeout=self._poll + 5)
        self._thread = None
        self.listening.clear()

    def _run(self) -> None:
        backoff = 0.5
        while not self._stop.is_set():
            try:
                with psycopg.connect(self._dsn, autocommit=True, connect_timeout=3) as conn:
                    conn.execute(f"LISTEN {CHANNEL}")
                    self.listening.set()
                    backoff = 0.5
                    while not self._stop.is_set():
                        for note in conn.notifies(timeout=self._poll):
                            self._dispatch(note.payload)
            except psycopg.Error as exc:
                self.listening.clear()
                logger.warning(
                    "event listener disconnected",
                    extra={"fields": {"error_type": type(exc).__name__}},
                )
                # Streams cannot know what they missed: ask every client to refetch.
                self._dispatch_all({"type": "resync", "id": str(uuid.uuid4())})
                self._stop.wait(backoff)
                backoff = min(backoff * 2, 10.0)

    # -- fan-out --

    def subscribe(self, org_id: uuid.UUID) -> Subscription:
        sub = Subscription(org_id=str(org_id), loop=asyncio.get_running_loop())
        with self._lock:
            self._subs.add(sub)
        self.start()
        return sub

    def unsubscribe(self, sub: Subscription) -> None:
        with self._lock:
            self._subs.discard(sub)

    def _dispatch(self, payload: str) -> None:
        try:
            event = json.loads(payload)
        except ValueError:
            return
        with self._lock:
            targets = [s for s in self._subs if s.org_id == event.get("org_id")]
        for sub in targets:
            _deliver(sub, event)

    def _dispatch_all(self, event: dict[str, Any]) -> None:
        with self._lock:
            targets = list(self._subs)
        for sub in targets:
            _deliver(sub, event)


def _deliver(sub: Subscription, event: dict[str, Any]) -> None:
    def put() -> None:
        try:
            sub.queue.put_nowait(event)
        except asyncio.QueueFull:
            sub.overflowed = True

    with contextlib.suppress(RuntimeError):  # the stream's event loop is already closed
        sub.loop.call_soon_threadsafe(put)


@lru_cache
def get_broker() -> EventBroker:
    """FastAPI dependency: the broker of this process (overridden in tests)."""
    return EventBroker(get_settings().database_url)
