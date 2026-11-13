"""Request body size limit (SEC-04).

A pure ASGI middleware, so it also works for chunked bodies without `Content-Length`:

- a declared `Content-Length` above the limit is refused before the body is read;
- otherwise the received bytes are counted; once over the limit the rest of the body is
  dropped, the application sees an empty end of body, and whatever it would answer is
  replaced by `413 PAYLOAD_TOO_LARGE`.

Multipart requests (file uploads) get a larger limit than JSON requests. The per-file
limit itself (10 MiB) is checked again by the upload endpoint.
"""

import json
from typing import Any

from starlette.types import ASGIApp, Message, Receive, Scope, Send


class BodySizeLimitMiddleware:
    def __init__(self, app: ASGIApp, *, max_body_bytes: int, max_upload_body_bytes: int) -> None:
        self.app = app
        self.max_body = max_body_bytes
        self.max_upload_body = max_upload_body_bytes

    def _limit(self, scope: Scope) -> int:
        for name, value in scope.get("headers", []):
            if name == b"content-type" and value.lower().startswith(b"multipart/form-data"):
                return self.max_upload_body
        return self.max_body

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        limit = self._limit(scope)
        for name, value in scope.get("headers", []):
            if name == b"content-length":
                try:
                    declared = int(value)
                except ValueError:
                    declared = 0
                if declared > limit:
                    await _send_413(scope, send, limit)
                    return

        received = 0
        too_large = False
        replied = False

        async def limited_receive() -> Message:
            nonlocal received, too_large
            if too_large:
                return {"type": "http.request", "body": b"", "more_body": False}
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    too_large = True
                    return {"type": "http.request", "body": b"", "more_body": False}
            return message

        async def guarded_send(message: Message) -> None:
            nonlocal replied
            if too_large:
                if not replied:
                    replied = True
                    await _send_413(scope, send, limit)
                return
            await send(message)

        await self.app(scope, limited_receive, guarded_send)
        if too_large and not replied:
            await _send_413(scope, send, limit)


async def _send_413(scope: Scope, send: Send, limit: int) -> None:
    state: dict[str, Any] = scope.get("state") or {}
    body = json.dumps(
        {
            "error": {
                "code": "PAYLOAD_TOO_LARGE",
                "message": f"The request body may be at most {limit} bytes",
                "details": {"max_bytes": limit},
                "request_id": state.get("request_id"),
            }
        }
    ).encode()
    await send(
        {
            "type": "http.response.start",
            "status": 413,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode()),
                (b"connection", b"close"),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})
