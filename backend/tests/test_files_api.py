"""Uploaded images (COMM-05/06, SEC-04, REQ-01, COMM-02 attachments)."""

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError

from app.core.config import get_settings
from app.main import app
from app.models import EvidenceFile
from tests.conftest import TEST_CLIENT_IP
from tests.factories import make_assignment, make_request
from tests.images import image_bytes, png
from tests.request_env import API, Env


def _code(resp: Any) -> str:
    return resp.json()["error"]["code"]


def _rows(env: Env) -> int:
    env.db.expire_all()
    return env.db.scalar(select(func.count()).select_from(EvidenceFile)) or 0


def _files_on_disk(upload_dir: Path) -> list[Path]:
    return [p for p in upload_dir.rglob("*") if p.is_file()]


def _photo(env: Env, req: Any, data: bytes | None = None, **kw: Any) -> Any:
    return env.upload(req.id, env.customer, png() if data is None else data, kind="REQUEST", **kw)


# --- COMM-05: what is accepted ----------------------------------------------------------------


def test_valid_image_is_stored_and_served_to_the_owner(env: Env, upload_dir: Path) -> None:
    req = env.request("SUBMITTED")
    data = png("blue", (40, 30))
    resp = _photo(env, req, data, filename="leak.png")
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert (body["kind"], body["content_type"]) == ("REQUEST", "image/png")
    assert (body["width"], body["height"], body["size_bytes"]) == (40, 30, len(data))
    assert body["original_name"] == "leak.png"

    # Stored under <upload_dir>/<org_id>/<uuid>.png, never under the client's name.
    [stored] = _files_on_disk(upload_dir)
    assert stored.parent.name == str(env.w.org_a.id)
    assert stored.name != "leak.png" and stored.suffix == ".png"
    assert stored.read_bytes() == data

    content = env.client.get(body["content_url"], headers=env.customer)
    assert content.status_code == 200
    assert content.content == data
    assert content.headers["content-type"] == "image/png"
    assert content.headers["x-content-type-options"] == "nosniff"

    detail = env.get(f"/requests/{req.id}", env.customer).json()
    assert [a["id"] for a in detail["attachments"]] == [body["id"]]
    assert any(e["kind"] == "FILE_ADDED" for e in detail["timeline"])
    assert [f["id"] for f in env.get(f"/requests/{req.id}/files", env.dispatcher).json()] == [
        body["id"]
    ]


@pytest.mark.parametrize("fmt", ["JPEG", "WEBP"])
def test_jpeg_and_webp_are_accepted(env: Env, fmt: str) -> None:
    req = env.request("SUBMITTED")
    resp = _photo(env, req, image_bytes(fmt), filename="p.bin", content_type="application/x")
    assert resp.status_code == 201, resp.text
    assert resp.json()["content_type"] == f"image/{fmt.lower()}"


def test_text_file_renamed_to_jpg_is_rejected(env: Env, upload_dir: Path) -> None:
    req = env.request("SUBMITTED")
    fake = b"This is plain text pretending to be a photo.\n" * 20
    resp = _photo(env, req, fake, filename="photo.jpg", content_type="image/jpeg")
    assert resp.status_code == 422
    assert _code(resp) == "INVALID_IMAGE"
    assert _rows(env) == 0 and _files_on_disk(upload_dir) == []


def test_other_formats_and_broken_images_are_rejected(env: Env) -> None:
    req = env.request("SUBMITTED")
    gif = image_bytes("GIF")
    truncated = image_bytes("JPEG", (200, 200))[:300]
    for data in (gif, truncated, b""):
        resp = _photo(env, req, data, filename="x.jpg", content_type="image/jpeg")
        assert resp.status_code == 422, data[:10]
        assert _code(resp) == "INVALID_IMAGE"
    assert _rows(env) == 0


def test_content_type_comes_from_the_content_not_the_name(env: Env) -> None:
    req = env.request("SUBMITTED")
    resp = _photo(env, req, png(), filename="looks-like.jpg", content_type="image/jpeg")
    assert resp.status_code == 201
    assert resp.json()["content_type"] == "image/png"


def test_file_over_10_mib_is_413(env: Env, upload_dir: Path) -> None:
    req = env.request("SUBMITTED")
    limit = get_settings().max_upload_bytes
    resp = _photo(env, req, b"\xff" * (limit + 1), filename="big.jpg")
    assert resp.status_code == 413
    assert _code(resp) == "FILE_TOO_LARGE"
    # A body far over the limit is refused by the body-size middleware.
    resp = _photo(env, req, b"\xff" * (limit + 2 * 1024 * 1024), filename="huge.jpg")
    assert resp.status_code == 413
    assert _code(resp) == "PAYLOAD_TOO_LARGE"
    assert _rows(env) == 0 and _files_on_disk(upload_dir) == []


def test_too_many_pixels_is_refused_before_decoding(env: Env) -> None:
    req = env.request("SUBMITTED")
    # 12000 x 12000 one-bit image: a few KB as PNG, 144 megapixels when decoded.
    buf = __import__("io").BytesIO()
    Image.new("1", (12000, 12000)).save(buf, format="PNG")
    resp = _photo(env, req, buf.getvalue(), filename="bomb.png")
    assert resp.status_code == 422
    assert _code(resp) == "IMAGE_TOO_LARGE"


def test_dimension_limit_is_enforced(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "max_image_side", 100)
    req = env.request("SUBMITTED")
    resp = _photo(env, req, png(size=(101, 10)))
    assert resp.status_code == 422 and _code(resp) == "IMAGE_TOO_LARGE"
    assert _photo(env, req, png(size=(100, 10))).status_code == 201


def test_client_file_name_is_only_text(env: Env, upload_dir: Path) -> None:
    req = env.request("SUBMITTED")
    resp = _photo(env, req, filename="../../etc/passwd.png")
    assert resp.status_code == 201
    assert resp.json()["original_name"] == "passwd.png"
    [stored] = _files_on_disk(upload_dir)
    assert stored.resolve().is_relative_to(upload_dir.resolve())


# --- REQ-01: at most three request photos -----------------------------------------------------


def test_fourth_request_photo_is_409(env: Env) -> None:
    req = env.request("SUBMITTED")
    for color in ("red", "green", "blue"):
        assert _photo(env, req, png(color)).status_code == 201
    resp = _photo(env, req, png("white"))
    assert resp.status_code == 409
    assert _code(resp) == "TOO_MANY_PHOTOS"
    assert _rows(env) == 3


def test_parallel_uploads_never_exceed_three_photos(env: Env) -> None:
    """Four uploads at once with two photos stored: the request row lock lets one win."""
    req = env.request("SUBMITTED")
    for color in ("red", "green"):
        assert _photo(env, req, png(color)).status_code == 201
    hdrs = env.customer
    barrier = threading.Barrier(4)

    def run(index: int) -> int:
        with TestClient(app, client=(TEST_CLIENT_IP, 50300 + index)) as c:
            barrier.wait()
            return c.post(
                f"{API}/requests/{req.id}/files",
                headers=hdrs,
                files={"file": (f"p{index}.png", png(size=(9 + index, 9)), "image/png")},
                data={"kind": "REQUEST", "client_command_id": str(uuid.uuid4())},
            ).status_code

    with ThreadPoolExecutor(max_workers=4) as pool:
        statuses = sorted(pool.map(run, range(4)))
    assert statuses == [201, 409, 409, 409]
    assert _rows(env) == 3


def test_only_the_customer_adds_request_photos(env: Env) -> None:
    req = env.request("TRIAGED")
    resp = env.upload(req.id, env.dispatcher, png(), kind="REQUEST")
    assert resp.status_code == 403 and _code(resp) == "FILE_KIND_FORBIDDEN"
    closed = env.request("CLOSED")
    resp = env.upload(closed.id, env.customer, png(), kind="REQUEST")
    assert resp.status_code == 409 and _code(resp) == "REQUEST_FINAL"


def test_work_photos_only_by_the_assigned_technician_during_work(env: Env) -> None:
    req = env.request("ACCEPTED")
    make_assignment(env.db, req, env.tech_a, env.w.dispatcher_a, status="ACCEPTED")
    resp = env.upload(req.id, env.technician, png(), kind="EVIDENCE")
    assert resp.status_code == 409 and _code(resp) == "REQUEST_NOT_IN_PROGRESS"
    resp = env.upload(req.id, env.customer, png(), kind="EVIDENCE")
    assert resp.status_code == 403 and _code(resp) == "NOT_ASSIGNED_TECHNICIAN"
    # Another technician does not even see the request.
    resp = env.upload(req.id, env.h(env.technician2_a), png(), kind="EVIDENCE")
    assert resp.status_code == 404


# --- COMM-06: only authorized users get the bytes ---------------------------------------------


def test_file_of_another_org_is_404(env: Env) -> None:
    req = env.request("SUBMITTED")
    file_id = _photo(env, req).json()["id"]
    # admin of org B, and `multi` (DISPATCHER in A) acting in org B.
    for hdrs in (env.h(env.w.admin_b, env.w.org_b), env.h(env.w.multi, env.w.org_b)):
        resp = env.client.get(f"{API}/files/{file_id}/content", headers=hdrs)
        assert resp.status_code == 404 and _code(resp) == "FILE_NOT_FOUND"
        assert env.get(f"/requests/{req.id}/files", hdrs).status_code == 404
    # Org B's own file is invisible from org A as well.
    req_b = make_request(
        env.db, env.w.org_b, env.w.multi, env.property_b, env.category_b, status="SUBMITTED"
    )
    b_file = env.upload(req_b.id, env.h(env.w.multi, env.w.org_b), png(), kind="REQUEST")
    assert b_file.status_code == 201, b_file.text
    resp = env.client.get(f"{API}/files/{b_file.json()['id']}/content", headers=env.admin)
    assert resp.status_code == 404


def test_other_customer_and_unassigned_technician_get_404(env: Env) -> None:
    req = env.request("SUBMITTED")
    file_id = _photo(env, req).json()["id"]
    for hdrs in (env.customer2, env.technician):
        resp = env.client.get(f"{API}/files/{file_id}/content", headers=hdrs)
        assert resp.status_code == 404
    assert env.client.get(f"{API}/files/{file_id}/content").status_code == 401


def test_content_accepts_org_id_query_for_img_tags(env: Env) -> None:
    req = env.request("SUBMITTED")
    file_id = _photo(env, req).json()["id"]
    bearer = {"Authorization": env.customer["Authorization"]}
    url = f"{API}/files/{file_id}/content"
    assert env.client.get(url, headers=bearer).status_code == 400  # no org at all
    resp = env.client.get(url, headers=bearer, params={"org_id": str(env.w.org_a.id)})
    assert resp.status_code == 200
    resp = env.client.get(url, headers=env.customer, params={"org_id": str(env.w.org_b.id)})
    assert resp.status_code == 400 and _code(resp) == "ORG_MISMATCH"
    # The customer has no membership in org B: 404, as everywhere else.
    resp = env.client.get(url, headers=bearer, params={"org_id": str(env.w.org_b.id)})
    assert resp.status_code == 404


def test_missing_bytes_on_disk_are_404_not_500(env: Env, upload_dir: Path) -> None:
    req = env.request("SUBMITTED")
    file_id = _photo(env, req).json()["id"]
    for path in _files_on_disk(upload_dir):
        path.unlink()
    resp = env.client.get(f"{API}/files/{file_id}/content", headers=env.customer)
    assert resp.status_code == 404


# --- COMM-02: note attachments ----------------------------------------------------------------


def _in_progress(env: Env) -> Any:
    req = env.request("IN_PROGRESS")
    make_assignment(env.db, req, env.tech_a, env.w.dispatcher_a, status="IN_PROGRESS")
    return req


def test_internal_note_attachment_is_hidden_from_the_customer(env: Env) -> None:
    req = _in_progress(env)
    file_id = env.upload(req.id, env.technician, png()).json()["id"]
    url = f"{API}/files/{file_id}/content"
    # Not attached yet: only the uploader sees it.
    assert env.client.get(url, headers=env.technician).status_code == 200
    assert env.client.get(url, headers=env.dispatcher).status_code == 404

    note = env.post(
        f"/requests/{req.id}/notes",
        env.technician,
        {
            "body": "Compressor photo for the office",
            "visibility": "INTERNAL",
            "client_command_id": str(uuid.uuid4()),
            "attachment_ids": [file_id],
        },
    )
    assert note.status_code == 201, note.text
    assert [a["id"] for a in note.json()["attachments"]] == [file_id]
    assert env.client.get(url, headers=env.dispatcher).status_code == 200
    assert env.client.get(url, headers=env.customer).status_code == 404
    customer_view = env.get(f"/requests/{req.id}", env.customer).json()
    assert file_id not in {a["id"] for a in customer_view["attachments"]}
    assert file_id not in str(customer_view["timeline"])
    notes = env.get(f"/requests/{req.id}/notes", env.dispatcher).json()["items"]
    assert [a["id"] for a in notes[0]["attachments"]] == [file_id]


def test_public_note_attachment_is_visible_to_the_customer(env: Env) -> None:
    req = env.request("SUBMITTED")
    file_id = env.upload(req.id, env.customer, png()).json()["id"]
    resp = env.post(
        f"/requests/{req.id}/notes",
        env.customer,
        {
            "body": "One more view",
            "client_command_id": str(uuid.uuid4()),
            "attachment_ids": [file_id],
        },
    )
    assert resp.status_code == 201
    url = f"{API}/files/{file_id}/content"
    assert env.client.get(url, headers=env.dispatcher).status_code == 200
    assert env.client.get(url, headers=env.customer).status_code == 200


def test_attachment_cannot_be_reused_or_borrowed(env: Env) -> None:
    req = _in_progress(env)
    mine = env.upload(req.id, env.technician, png()).json()["id"]
    theirs = env.upload(req.id, env.customer, png("blue")).json()["id"]

    def note(file_id: str, hdrs: dict[str, str]) -> Any:
        return env.post(
            f"/requests/{req.id}/notes",
            hdrs,
            {
                "body": "See photo",
                "client_command_id": str(uuid.uuid4()),
                "attachment_ids": [file_id],
            },
        )

    resp = note(theirs, env.technician)
    assert resp.status_code == 404 and _code(resp) == "ATTACHMENT_NOT_FOUND"
    assert note(mine, env.technician).status_code == 201
    resp = note(mine, env.technician)
    assert resp.status_code == 409 and _code(resp) == "ATTACHMENT_ALREADY_USED"


def test_attached_file_row_is_immutable_in_the_database(env: Env) -> None:
    req = env.request("SUBMITTED")
    file_id = _photo(env, req).json()["id"]
    with pytest.raises(DBAPIError, match="immutable"):
        env.db.execute(
            text("UPDATE evidence_files SET storage_name = 'x.png' WHERE id = :id"),
            {"id": file_id},
        )
    env.db.rollback()
    with pytest.raises(DBAPIError, match="cannot be deleted"):
        env.db.execute(text("DELETE FROM evidence_files WHERE id = :id"), {"id": file_id})
    env.db.rollback()


# --- API-03/04: idempotent upload, no half-written records ------------------------------------


def test_upload_is_idempotent_by_client_command_id(env: Env, upload_dir: Path) -> None:
    req = env.request("SUBMITTED")
    command = uuid.uuid4()
    first = _photo(env, req, png("red"), command_id=command)
    again = _photo(env, req, png("red"), command_id=command)
    assert first.status_code == again.status_code == 201
    assert first.json() == again.json()
    assert _rows(env) == 1 and len(_files_on_disk(upload_dir)) == 1
    other = _photo(env, req, png("blue"), command_id=command)
    assert other.status_code == 409 and _code(other) == "IDEMPOTENCY_KEY_REUSED"
    assert _rows(env) == 1 and len(_files_on_disk(upload_dir)) == 1


def test_failed_upload_leaves_no_row_and_no_file(
    env: Env, upload_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The bytes are written, then the transaction fails: both disappear (SEC-04)."""
    from app.core.errors import ApiError
    from app.services import files

    def broken_audit(*args: Any, **kwargs: Any) -> None:
        raise ApiError(409, "SIMULATED_FAILURE", "Simulated failure after the write")

    monkeypatch.setattr(files, "audit", broken_audit)
    req = env.request("SUBMITTED")
    resp = _photo(env, req)
    assert resp.status_code == 409 and _code(resp) == "SIMULATED_FAILURE"
    assert _rows(env) == 0
    assert _files_on_disk(upload_dir) == []  # neither the final file nor a .part file
    monkeypatch.undo()
    assert _photo(env, req).status_code == 201  # the command was not remembered
