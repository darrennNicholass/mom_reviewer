"""Reject unauthorized reviews before multipart parsing and bound HTTP bodies."""
from fastapi import HTTPException
from starlette.requests import Request
from starlette.responses import JSONResponse

from .auth import COOKIE

HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; object-src 'none'; form-action 'self'",
}


class SecurityMiddleware:
    def __init__(self, app, settings, gate):
        self.app, self.settings, self.gate = app, settings, gate

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        request = Request(scope)
        path = scope["path"].rstrip("/")
        started = False

        async def secured_send(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                headers = [(k, v) for k, v in message.get("headers", [])
                           if k.lower() not in {h.lower().encode() for h in HEADERS}]
                headers.extend((k.lower().encode(), v.encode()) for k, v in HEADERS.items())
                message["headers"] = headers
            await send(message)

        async def reject(status, text):
            await JSONResponse({"detail": text}, status_code=status)(scope, receive, secured_send)

        if request.method == "POST":
            origin = request.headers.get("origin")
            own_origin = str(request.base_url).rstrip("/")
            if self.settings.production:
                own_origin = "https://" + request.url.netloc
            allowed = {own_origin, *self.settings.frontend_origins}
            if (origin and origin not in allowed) or request.headers.get("sec-fetch-site") == "cross-site":
                return await reject(403, "This request origin is not allowed.")
        if path == "/review" and not self.gate.authenticated(request.cookies.get(COOKIE)):
            return await reject(401, "Please sign in as an AIESEC member to review a document.")
        limit = self.settings.max_upload_bytes + 64 * 1024 if path == "/review" else 4096
        if request.method == "POST":
            try:
                length = int(request.headers.get("content-length", "0"))
                if length < 0:
                    raise ValueError()
            except ValueError:
                return await reject(400, "Invalid request size.")
            if length > limit:
                return await reject(413, "The upload exceeds the allowed size.")
        received = 0

        async def bounded_receive():
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    raise HTTPException(413, "The upload exceeds the allowed size.")
            return message

        try:
            await self.app(scope, bounded_receive, secured_send)
        except HTTPException as error:
            if not started:
                await reject(error.status_code, error.detail)
        except Exception:
            # Never turn a provider/native exception into a response or log dump.
            if not started:
                await reject(500, "Something went wrong. Please try again.")
