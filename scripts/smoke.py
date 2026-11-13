"""Smoke test of a running, seeded FixFlow (QA-08). Real HTTP requests only.

Happy path: a customer files a request, the dispatcher triages and assigns it, the
technician accepts, starts, writes a note, uploads a photo and completes it, the customer
closes it (CLOSED). Expected refusals: wrong role (403), illegal transition (409),
overlapping assignment (409 ASSIGNMENT_CONFLICT), idempotent replay vs. reused key (409),
another organization (404), no session (401). Anything else -> exit code 1.

Safe to repeat: every run creates its own requests and picks a free future slot.
Usage: ./scripts/smoke.sh   (API_BASE_URL defaults to http://localhost:8000)
"""

import uuid
from datetime import timedelta

from fixflow_http import (
    Failure,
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

ALATOO, ISSYK = "alatoo-service", "issyk-care"
TECH_NAME = "Timur Technician"  # tech.a@demo.fixflow.local


def new_request(cust_token: str, org: str, title: str) -> dict:
    props = expect(call("GET", "/properties", token=cust_token, org=org), 200, "customer sites")
    site = next(p for p in props["items"] if p["name"] == "Tunduk Business Center")
    cats = expect(call("GET", "/categories", token=cust_token, org=org), 200, "categories")
    cat = next(c for c in cats["items"] if c["name"] == "Electrical repair")
    return expect(
        call(
            "POST",
            "/requests",
            token=cust_token,
            org=org,
            json_body={
                "title": title,
                "description": "Smoke test: sockets in the storage room have no power at all.",
                "category_id": cat["id"],
                "property_id": site["id"],
                "priority": "NORMAL",
            },
        ),
        201,
        f"customer creates request '{title}'",
    )


def move(
    token: str, org: str, req_id: str, to: str, what: str, status: int = 200, **extra: str
) -> dict:
    """A lifecycle transition; a 409 must be ILLEGAL_TRANSITION (not some other conflict)."""
    body = {"to_status": to, **extra}
    resp = call("POST", f"/requests/{req_id}/transitions", token=token, org=org, json_body=body)
    return expect(resp, status, what, "ILLEGAL_TRANSITION" if status == 409 else None)


def assign_free_slot(disp_token: str, org: str, req_id: str, tz) -> tuple[str, str, str]:
    """First future weekday slot where the technician is eligible; returns (tech, start, end)."""
    for day in weekdays_from(today_in(tz) + timedelta(days=21), 120):
        for hhmm in ("10:00", "14:00"):
            start, end = slot(day, hhmm, 90, tz)
            cands = call(
                "GET",
                f"/requests/{req_id}/candidates?start_at={_q(start)}&end_at={_q(end)}"
                "&eligible_only=true&limit=100",
                token=disp_token,
                org=org,
            )
            if cands.status != 200:
                raise Failure(f"candidates: {cands.status} {cands.body}")
            tech = next((c for c in cands.body["items"] if c["full_name"] == TECH_NAME), None)
            if tech is None:
                continue
            body = {"technician_id": tech["technician_id"], "start_at": start, "end_at": end}
            resp = call(
                "POST", f"/requests/{req_id}/assignment", token=disp_token, org=org, json_body=body
            )
            if resp.status == 201:
                print(f"  ok  dispatcher assigns {TECH_NAME} {start} -> 201")
                return tech["technician_id"], start, end
            if resp.code != "ASSIGNMENT_CONFLICT":
                raise Failure(f"assignment: {resp.status} {resp.body}")
    raise Failure("no free slot for the technician in the next 120 weekdays")


def _q(value: str) -> str:
    from urllib.parse import quote

    return quote(value, safe="")


def main() -> None:
    print("FixFlow smoke test")
    expect(call("GET", "/health/ready"), 200, "readiness")
    expect(call("GET", "/requests"), 401, "no session", "UNAUTHENTICATED")

    cust = login("customer.a@demo.fixflow.local")
    disp = login("dispatcher.a@demo.fixflow.local")
    tech = login("tech.a@demo.fixflow.local")
    other = login("admin.b@demo.fixflow.local")
    org = cust.org(ALATOO)
    tz = zone(cust.orgs[ALATOO]["timezone"])
    run_id = uuid.uuid4().hex[:6]

    print("\n1. Customer files a request")
    req = new_request(cust.token, org, f"Smoke {run_id}: storage room sockets")
    rid = req["id"]
    move(cust.token, org, rid, "TRIAGED", "customer may not triage", status=403)

    print("\n2. Dispatcher triages and assigns")
    move(disp.token, org, rid, "TRIAGED", "dispatcher triages")
    tech_id, start, end = assign_free_slot(disp.token, org, rid, tz)

    print("\n3. Overlapping assignment of the same technician is refused")
    rival = new_request(cust.token, org, f"Smoke {run_id}: rival in the same slot")
    move(disp.token, org, rival["id"], "TRIAGED", "dispatcher triages the rival")
    expect(
        call(
            "POST",
            f"/requests/{rival['id']}/assignment",
            token=disp.token,
            org=org,
            json_body={"technician_id": tech_id, "start_at": start, "end_at": end},
        ),
        409,
        "same technician, overlapping time",
        "ASSIGNMENT_CONFLICT",
    )
    move(
        disp.token,
        org,
        rival["id"],
        "CANCELED",
        "dispatcher cancels the rival",
        reason="Smoke test cleanup",
    )

    print("\n4. Technician does the work")
    move(tech.token, org, rid, "ACCEPTED", "technician accepts")
    move(tech.token, org, rid, "IN_PROGRESS", "technician starts")
    move(tech.token, org, rid, "CLOSED", "IN_PROGRESS -> CLOSED is illegal", status=409)
    command = str(uuid.uuid4())
    note = {
        "body": "Found a loose wire in the junction box.",
        "visibility": "PUBLIC",
        "client_command_id": command,
    }
    first = expect(
        call("POST", f"/requests/{rid}/notes", token=tech.token, org=org, json_body=note),
        201,
        "technician adds a note",
    )
    again = call("POST", f"/requests/{rid}/notes", token=tech.token, org=org, json_body=note)
    if again.status not in (200, 201) or again.body.get("id") != first["id"]:
        raise Failure(f"replayed note should return the same note, got {again.status} {again.body}")
    print(f"  ok  offline replay of the same note -> {again.status}, same note id")
    expect(
        call(
            "POST",
            f"/requests/{rid}/notes",
            token=tech.token,
            org=org,
            json_body={**note, "body": "Different text with the same command id."},
        ),
        409,
        "same command id, different content",
        "IDEMPOTENCY_KEY_REUSED",
    )
    data, ctype = multipart(
        {"kind": "EVIDENCE", "client_command_id": str(uuid.uuid4())}, "file", "done.png", png()
    )
    expect(
        call(
            "POST",
            f"/requests/{rid}/files",
            token=tech.token,
            org=org,
            data=data,
            content_type=ctype,
        ),
        201,
        "technician uploads a work photo",
    )
    move(
        tech.token,
        org,
        rid,
        "COMPLETED",
        "technician completes",
        note="Replaced the junction box terminal and tested all sockets.",
    )

    print("\n5. Customer closes")
    closed = move(cust.token, org, rid, "CLOSED", "customer closes")
    if closed["status"] != "CLOSED":
        raise Failure(f"expected status CLOSED, got {closed['status']}")

    print("\n6. Another organization cannot see it")
    expect(
        call("GET", f"/requests/{rid}", token=other.token, org=other.org(ISSYK)),
        404,
        "Issyk-Kul admin reads an Ala-Too request",
    )
    expect(
        call("GET", f"/requests/{rid}", token=other.token, org=org),
        404,
        "Issyk-Kul admin sends the Ala-Too org id",
    )

    print("\nSMOKE TEST PASSED")


if __name__ == "__main__":
    run(main)
