"""Race demo (SEED-06): parallel commands against a running, seeded FixFlow - no external
services. Shows that PostgreSQL, not process memory, picks exactly one winner.

1. N dispatchers assign the same technician to the same slot at the same moment
   -> exactly one 201, all others 409 ASSIGNMENT_CONFLICT, one active visit.
2. More parallel write-offs than items in stock -> exactly `stock` succeed, the rest
   409 INSUFFICIENT_STOCK, stock ends at 0 (never negative).
3. Offline replay (what the Android outbox does after a lost connection): the same
   note sent several times in parallel with one client_command_id -> one note; the same
   id with other content -> 409 IDEMPOTENCY_KEY_REUSED.

Each run creates its own requests (titles start with "Race demo") and its own stock
item, which is deactivated at the end, so the demo data stays as seeded.
Usage: ./scripts/race-demo.sh [--parallel N]   (default N = 8)
"""

import argparse
import threading
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from typing import Any

from fixflow_http import (
    Failure,
    Resp,
    call,
    expect,
    login,
    multipart,
    png,
    run,
    slot,
    today_in,
    weekdays_from,
    zone,
)
from smoke import ALATOO, TECH_NAME, _q, move, new_request


def in_parallel(jobs: list[dict[str, Any]]) -> list[Resp]:
    """Send every request at the same moment: threads wait on a barrier first."""
    barrier = threading.Barrier(len(jobs))

    def send(job: dict[str, Any]) -> Resp:
        barrier.wait()
        return call(**job)

    with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
        return list(pool.map(send, jobs))


def summary(results: list[Resp]) -> Counter[str]:
    return Counter(f"{r.status} {r.code or ''}".strip() for r in results)


def free_slot(token: str, org: str, req_id: str, tz) -> tuple[str, str, str]:
    for day in weekdays_from(today_in(tz) + timedelta(days=60), 200):
        start, end = slot(day, "15:00", 90, tz)
        cands = call(
            "GET",
            f"/requests/{req_id}/candidates?start_at={_q(start)}&end_at={_q(end)}"
            "&eligible_only=true&limit=100",
            token=token,
            org=org,
        )
        tech = next((c for c in cands.body["items"] if c["full_name"] == TECH_NAME), None)
        if tech is not None:
            return tech["technician_id"], start, end
    raise Failure("no free slot found")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--parallel", type=int, default=8)
    n = max(2, parser.parse_args().parallel)

    cust = login("customer.a@demo.fixflow.local")
    disp = login("dispatcher.a@demo.fixflow.local")
    admin = login("admin.a@demo.fixflow.local")
    tech = login("tech.a@demo.fixflow.local")
    org = cust.org(ALATOO)
    tz = zone(cust.orgs[ALATOO]["timezone"])
    run_id = uuid.uuid4().hex[:6]

    print(f"\n1. {n} parallel assignments of one technician to one slot")
    reqs = [new_request(cust.token, org, f"Race demo {run_id} #{i + 1}") for i in range(n)]
    for r in reqs:
        move(disp.token, org, r["id"], "TRIAGED", "triage")
    tech_id, start, end = free_slot(disp.token, org, reqs[0]["id"], tz)
    staff = [disp.token, admin.token]
    results = in_parallel(
        [
            {
                "method": "POST",
                "path": f"/requests/{r['id']}/assignment",
                "token": staff[i % 2],
                "org": org,
                "json_body": {"technician_id": tech_id, "start_at": start, "end_at": end},
            }
            for i, r in enumerate(reqs)
        ]
    )
    print(f"  results: {dict(summary(results))}")
    if summary(results) != Counter({"201": 1, "409 ASSIGNMENT_CONFLICT": n - 1}):
        raise Failure("expected exactly one winner and only ASSIGNMENT_CONFLICT for the rest")
    winner = reqs[[r.status for r in results].index(201)]
    for r, res in zip(reqs, results, strict=True):
        if res.status != 201:
            move(disp.token, org, r["id"], "CANCELED", "cancel a loser", reason="Race demo cleanup")

    print("\n2. More parallel write-offs than items in stock")
    stock = max(1, n // 2)
    item = expect(
        call(
            "POST",
            "/inventory/items",
            token=admin.token,
            org=org,
            json_body={
                "code": f"RACE-{run_id}",
                "name": f"Race demo item {run_id}",
                "unit": "pcs",
                "unit_price_tyiyn": 100_00,
                "initial_quantity": stock,
            },
        ),
        201,
        f"admin creates a test item with {stock} pcs",
    )
    move(tech.token, org, winner["id"], "ACCEPTED", "technician accepts")
    move(tech.token, org, winner["id"], "IN_PROGRESS", "technician starts")
    results = in_parallel(
        [
            {
                "method": "POST",
                "path": f"/requests/{winner['id']}/materials",
                "token": tech.token,
                "org": org,
                "json_body": {
                    "item_id": item["id"],
                    "quantity": 1,
                    "client_command_id": str(uuid.uuid4()),
                },
            }
            for _ in range(n)
        ]
    )
    print(f"  results: {dict(summary(results))}")
    if summary(results) != Counter({"201": stock, "409 INSUFFICIENT_STOCK": n - stock}):
        raise Failure(f"expected {stock} successful write-offs and only INSUFFICIENT_STOCK")
    left = expect(
        call("GET", f"/inventory/items/{item['id']}", token=admin.token, org=org),
        200,
        "read the stock",
    )
    if left["on_hand"] != 0:
        raise Failure(f"stock should be exactly 0, is {left['on_hand']}")
    print("  ok  stock is 0, never negative")
    expect(
        call(
            "PATCH",
            f"/inventory/items/{item['id']}",
            token=admin.token,
            org=org,
            json_body={"is_active": False},
        ),
        200,
        "deactivate the test item",
    )

    print(f"\n3. Offline replay: one note sent {n} times in parallel with one command id")
    note = {
        "body": "Offline note: replaced the fuse.",
        "visibility": "INTERNAL",
        "client_command_id": str(uuid.uuid4()),
    }
    results = in_parallel(
        [
            {
                "method": "POST",
                "path": f"/requests/{winner['id']}/notes",
                "token": tech.token,
                "org": org,
                "json_body": note,
            }
            for _ in range(n)
        ]
    )
    ids = {r.body.get("id") for r in results if isinstance(r.body, dict)}
    print(f"  results: {dict(summary(results))}, distinct note ids: {len(ids)}")
    if any(r.status not in (200, 201) for r in results) or len(ids) != 1:
        raise Failure("every replay must return the same, single note")
    expect(
        call(
            "POST",
            f"/requests/{winner['id']}/notes",
            token=tech.token,
            org=org,
            json_body={**note, "body": "Other text, same command id."},
        ),
        409,
        "same command id, other content",
        "IDEMPOTENCY_KEY_REUSED",
    )

    # Finish the winner so the demo data has no half-done race requests.
    data, ctype = multipart(
        {"kind": "EVIDENCE", "client_command_id": str(uuid.uuid4())}, "file", "race.png", png()
    )
    expect(
        call(
            "POST",
            f"/requests/{winner['id']}/files",
            token=tech.token,
            org=org,
            data=data,
            content_type=ctype,
        ),
        201,
        "work photo",
    )
    move(
        tech.token,
        org,
        winner["id"],
        "COMPLETED",
        "technician completes",
        note="Race demo finished, all checks passed.",
    )
    move(cust.token, org, winner["id"], "CLOSED", "customer closes")
    print("\nRACE DEMO PASSED: the database decided every race")


if __name__ == "__main__":
    run(main)
