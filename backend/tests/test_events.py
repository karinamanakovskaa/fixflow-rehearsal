"""Live updates (API-06, SEC-07): SSE stream auth, LISTEN/NOTIFY across workers."""

import asyncio
import queue
import socket
import threading
import time
import uuid
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
import uvicorn
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.main import app
from app.services import events
from app.services.events import EventBroker, get_broker
from tests.request_env import API, Env
from tests.sched_env import Sched

STREAM = f"{API}/events/stream"


# --- auth -----------------------------------------------------------------------------------------


def test_stream_without_session_is_401(env: Env) -> None:
    resp = env.client.get(STREAM, params={"org_id": str(env.w.org_a.id)})
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "UNAUTHENTICATED"
    bad = {"Authorization": "Bearer not-a-real-token"}
    resp = env.client.get(STREAM, headers=bad, params={"org_id": str(env.w.org_a.id)})
    assert resp.status_code == 401


def test_stream_of_a_foreign_org_is_404(env: Env) -> None:
    bearer = {"Authorization": env.customer["Authorization"]}
    resp = env.client.get(STREAM, headers=bearer, params={"org_id": str(env.w.org_b.id)})
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "ORG_NOT_FOUND"
    assert env.client.get(STREAM, headers=bearer).status_code == 400  # no org at all


# --- LISTEN/NOTIFY between workers ----------------------------------------------------------------


def _publish(
    factory: sessionmaker[Session], org_id: uuid.UUID, marker: str, *, commit: bool
) -> None:
    with factory() as db:
        events.publish(db, org_id, "test.event", data={"marker": marker})
        if commit:
            db.commit()
        else:
            db.rollback()


def test_event_reaches_every_worker_only_after_commit(
    db_url: str, session_factory: sessionmaker[Session]
) -> None:
    """Two brokers = two API worker processes, each with its own LISTEN connection. A third
    connection publishes; both receive the committed event, neither the rolled-back one."""
    org_id = uuid.uuid4()
    worker1, worker2 = EventBroker(db_url, poll_seconds=0.2), EventBroker(db_url, poll_seconds=0.2)

    async def scenario() -> list[list[str]]:
        subs = [worker1.subscribe(org_id), worker2.subscribe(org_id)]
        other_org = worker1.subscribe(uuid.uuid4())
        for broker in (worker1, worker2):
            assert await asyncio.to_thread(broker.listening.wait, 10)
        await asyncio.to_thread(_publish, session_factory, org_id, "rolled-back", commit=False)
        await asyncio.to_thread(_publish, session_factory, org_id, "committed", commit=True)
        received = []
        for sub in subs:
            event = await asyncio.wait_for(sub.queue.get(), timeout=10)
            received.append([event["data"]["marker"]])
            assert sub.queue.empty()
        assert other_org.queue.empty()  # events are routed by org
        return received

    try:
        assert asyncio.run(scenario()) == [["committed"], ["committed"]]
    finally:
        worker1.stop()
        worker2.stop()


# --- end to end: a real server, a real stream -------------------------------------------------


class LiveServer:
    def __init__(self, port: int) -> None:
        self.base = f"http://127.0.0.1:{port}"
        config = uvicorn.Config(
            app,
            host="127.0.0.1",
            port=port,
            lifespan="off",
            log_level="warning",
            timeout_graceful_shutdown=1,
        )
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.server.run, daemon=True)

    def __enter__(self) -> "LiveServer":
        self.thread.start()
        deadline = time.monotonic() + 10
        while not self.server.started:
            assert time.monotonic() < deadline, "server did not start"
            time.sleep(0.02)
        return self

    def __exit__(self, *exc: object) -> None:
        self.server.should_exit = True
        self.thread.join(timeout=10)


class StreamReader:
    """Reads one SSE stream in a thread; parsed events land in a queue."""

    def __init__(self, url: str, headers: dict[str, str], params: dict[str, str]) -> None:
        self.events: queue.Queue[tuple[str, dict[str, Any]]] = queue.Queue()
        self.seen: list[tuple[str, dict[str, Any]]] = []
        self.status: int | None = None
        self._client = httpx.Client(timeout=httpx.Timeout(30, read=30))
        self._args = (url, headers, params)
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        import json

        url, headers, params = self._args
        try:
            with self._client.stream("GET", url, headers=headers, params=params) as resp:
                self.status = resp.status_code
                name = None
                for line in resp.iter_lines():
                    if line.startswith("event: "):
                        name = line.removeprefix("event: ")
                    elif line.startswith("data: ") and name:
                        self.events.put((name, json.loads(line.removeprefix("data: "))))
                        name = None
        except httpx.HTTPError:
            pass
        self.events.put(("<closed>", {}))

    def _drain(self) -> None:
        while not self.events.empty():
            self.seen.append(self.events.get_nowait())

    def next(self, wanted: str, timeout: float = 10) -> dict[str, Any]:
        """The first not yet returned event named `wanted` (other events are kept)."""
        deadline = time.monotonic() + timeout
        while True:
            self._drain()
            for index, (name, data) in enumerate(self.seen):
                if name == wanted:
                    del self.seen[index]
                    return data
            assert all(name != "<closed>" for name, _ in self.seen), f"closed before {wanted!r}"
            remaining = deadline - time.monotonic()
            assert remaining > 0, f"no {wanted!r} event; got {[n for n, _ in self.seen]}"
            self.seen.append(self.events.get(timeout=remaining))

    def names(self) -> list[str]:
        """Names of all events received and not yet returned by `next`."""
        self._drain()
        return [name for name, _ in self.seen]

    def close(self) -> None:
        self._client.close()


@pytest.fixture
def live(env: Env, db_url: str, monkeypatch: pytest.MonkeyPatch) -> Iterator[LiveServer]:
    """The real app on a free port, with the test DB and a broker listening on it."""
    monkeypatch.setattr(get_settings(), "sse_heartbeat_seconds", 0.5)
    broker = EventBroker(db_url, poll_seconds=0.2)
    app.dependency_overrides[get_broker] = lambda: broker
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    try:
        with LiveServer(port) as server:
            yield server
    finally:
        app.dependency_overrides.pop(get_broker, None)
        broker.stop()


def _open(live: LiveServer, env: Env, hdrs: dict[str, str]) -> StreamReader:
    reader = StreamReader(
        f"{live.base}{STREAM}",
        {"Authorization": hdrs["Authorization"]},
        {"org_id": str(env.w.org_a.id)},
    )
    assert reader.next("ready")["org_id"] == str(env.w.org_a.id)
    return reader


def test_stream_delivers_changes_to_the_right_people(live: LiveServer, sched: Sched) -> None:
    env = sched.env
    req = sched.triaged()
    technician = _open(live, env, env.technician)
    dispatcher = _open(live, env, env.dispatcher)
    stranger = _open(live, env, env.customer2)  # another customer of the same org
    try:
        time.sleep(0.5)  # let the broker's LISTEN connection come up
        assert sched.assign(req, env.tech_a, "11:00", "12:00").status_code == 201

        changed = dispatcher.next("request.changed")
        assert changed["request_id"] == str(req.id)
        assert changed["data"]["action"] == "assignment.created"
        assert technician.next("request.changed")["request_id"] == str(req.id)
        note = technician.next("notification.created")
        assert note["data"]["type"] == "assignment.created"

        time.sleep(1.0)
        leaked = [n for n in stranger.names() if n not in ("<closed>",)]
        assert "request.changed" not in leaked and "notification.created" not in leaked
        # The dispatcher made the change and gets no notification about it.
        assert "notification.created" not in dispatcher.names()
    finally:
        for r in (technician, dispatcher, stranger):
            r.close()


def test_revoked_session_ends_the_stream(live: LiveServer, env: Env) -> None:
    hdrs = env.customer2
    reader = _open(live, env, hdrs)
    try:
        assert env.client.post(f"{API}/auth/logout", headers=hdrs).status_code == 204
        reader.next("session_ended", timeout=10)
    finally:
        reader.close()
