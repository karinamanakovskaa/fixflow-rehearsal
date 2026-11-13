"""Tiny HTTP client for the FixFlow dev scripts (smoke test, race demo).

Standard library only, so the scripts run with any Python >= 3.11 on the host - no
packages, no external services. Logs in like the Android app (`client: mobile`, Bearer
token) and sends `X-Org-Id` on every org-scoped call.
"""

import json
import os
import struct
import sys
import urllib.error
import urllib.request
import uuid
import zlib
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta, timezone, tzinfo
from typing import Any

API = os.environ.get("API_BASE_URL", f"http://localhost:{os.environ.get('API_PORT', '8000')}")
# DEMO ONLY: the seed's shared password (docs/DEMO.md), never a real credential.
DEMO_PASSWORD = "demo-pass-2026"  # noqa: S105
TIMEOUT = 30


class Failure(Exception):
    """An unexpected result: the script stops with a non-zero exit code."""


@dataclass
class Resp:
    status: int
    body: Any

    @property
    def code(self) -> str | None:
        if isinstance(self.body, dict) and isinstance(self.body.get("error"), dict):
            return self.body["error"].get("code")
        return None


@dataclass
class User:
    email: str
    token: str
    orgs: dict[str, dict[str, Any]]  # organization slug -> membership

    def org(self, slug: str) -> str:
        return str(self.orgs[slug]["organization_id"])


def call(
    method: str,
    path: str,
    *,
    token: str | None = None,
    org: str | None = None,
    json_body: Any = None,
    data: bytes | None = None,
    content_type: str | None = None,
    headers: dict[str, str] | None = None,
) -> Resp:
    hdrs = {"Accept": "application/json", **(headers or {})}
    if token:
        hdrs["Authorization"] = f"Bearer {token}"
    if org:
        hdrs["X-Org-Id"] = org
    if json_body is not None:
        data = json.dumps(json_body).encode()
        hdrs["Content-Type"] = "application/json"
    elif content_type:
        hdrs["Content-Type"] = content_type
    if not API.startswith(("http://", "https://")):
        raise Failure(f"API_BASE_URL must be an http(s) URL, got {API!r}")
    url = f"{API}/api/v1{path}"
    req = urllib.request.Request(url, data=data, method=method, headers=hdrs)  # noqa: S310
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:  # noqa: S310 - local API
            raw, status = resp.read(), resp.status
    except urllib.error.HTTPError as exc:
        raw, status = exc.read(), exc.code
    except urllib.error.URLError as exc:
        raise Failure(f"{method} {path}: API not reachable at {API} ({exc.reason})") from exc
    try:
        body = json.loads(raw) if raw else None
    except ValueError:
        body = raw.decode(errors="replace")
    return Resp(status, body)


def expect(resp: Resp, status: int, what: str, code: str | None = None) -> Any:
    """Check the status (and error code); print one line; raise Failure otherwise."""
    if resp.status != status or (code is not None and resp.code != code):
        wanted = f"{status}" + (f" {code}" if code else "")
        raise Failure(f"{what}: expected {wanted}, got {resp.status} {json.dumps(resp.body)[:600]}")
    print(f"  ok  {what} -> {resp.status}{' ' + resp.code if resp.code else ''}")
    return resp.body


def login(email: str, password: str = DEMO_PASSWORD) -> User:
    body = expect(
        call(
            "POST",
            "/auth/login",
            json_body={"email": email, "password": password, "client": "mobile"},
        ),
        200,
        f"login {email}",
    )
    orgs = {m["organization_slug"]: m for m in body["memberships"]}
    return User(email, body["token"], orgs)


def png(width: int = 64, height: int = 48, rgb: tuple[int, int, int] = (40, 120, 200)) -> bytes:
    """A valid PNG image built with zlib (the API verifies uploads with Pillow)."""

    def chunk(kind: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(kind + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", crc)

    row = b"\x00" + bytes(rgb) * width
    raw = zlib.compress(row * height)
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", raw) + chunk(b"IEND", b"")


def multipart(
    fields: dict[str, str], file_field: str, filename: str, data: bytes
) -> tuple[bytes, str]:
    boundary = uuid.uuid4().hex
    parts = []
    for name, value in fields.items():
        disposition = f'Content-Disposition: form-data; name="{name}"'
        parts.append(f"--{boundary}\r\n{disposition}\r\n\r\n{value}\r\n".encode())
    parts.append(
        (
            f'--{boundary}\r\nContent-Disposition: form-data; name="{file_field}"; '
            f'filename="{filename}"\r\nContent-Type: image/png\r\n\r\n'
        ).encode()
        + data
        + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def zone(name: str) -> tzinfo:
    """The org timezone; a fixed offset if this Python has no tz database (Windows)."""
    try:
        from zoneinfo import ZoneInfo

        return ZoneInfo(name)
    except Exception:  # zoneinfo may have no data on Windows
        fixed = {"Asia/Bishkek": 6, "Asia/Almaty": 5, "UTC": 0}
        if name not in fixed:
            raise Failure(f"install the 'tzdata' package to handle timezone {name}") from None
        return timezone(timedelta(hours=fixed[name]))


def weekdays_from(start: date, count: int) -> list[date]:
    days, day = [], start
    while len(days) < count:
        if day.weekday() < 5:
            days.append(day)
        day += timedelta(days=1)
    return days


def slot(day: date, hhmm: str, minutes: int, tz: tzinfo) -> tuple[str, str]:
    hours, mins = map(int, hhmm.split(":"))
    start = datetime.combine(day, time(hours, mins), tzinfo=tz)
    return start.isoformat(), (start + timedelta(minutes=minutes)).isoformat()


def today_in(tz: tzinfo) -> date:
    return datetime.now(UTC).astimezone(tz).date()


def run(main: Any) -> None:
    """Run a script's main(); exit 1 with the reason on any unexpected result."""
    try:
        main()
    except Failure as exc:
        print(f"\nFAILED: {exc}", file=sys.stderr)
        sys.exit(1)
