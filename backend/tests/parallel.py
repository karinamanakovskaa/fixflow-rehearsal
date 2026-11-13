"""Fire several API calls at the same moment from separate threads.

Each thread has its own TestClient and therefore its own database session/connection,
so the outcome is decided by PostgreSQL (row locks, conditional UPDATEs, constraints),
never by process memory.
"""

import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from fastapi.testclient import TestClient

from app.main import app
from tests.conftest import TEST_CLIENT_IP
from tests.request_env import API


def post_in_parallel(
    jobs: list[tuple[str, dict[str, str], dict[str, Any]]],
) -> list[dict[str, Any]]:
    """POST every (path, headers, body) at once; returns [{status, body}] in job order."""
    barrier = threading.Barrier(len(jobs))

    def run(index: int) -> dict[str, Any]:
        path, hdrs, body = jobs[index]
        with TestClient(app, client=(TEST_CLIENT_IP, 50200 + index)) as c:
            barrier.wait()
            resp = c.post(f"{API}{path}", headers=hdrs, json=body)
            return {"status": resp.status_code, "body": resp.json()}

    with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
        return list(pool.map(run, range(len(jobs))))


def error_code(result: dict[str, Any]) -> str | None:
    return result["body"].get("error", {}).get("code")
