"""A shared member-password gate, not a user/account database."""
from collections import OrderedDict, deque
import hashlib
import hmac
import secrets
import time

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

SESSION_SECONDS = 4 * 60 * 60
COOKIE = "mom_member"


class MemberGate:
    def __init__(self, password: str):
        self.password_digest = hashlib.sha256(password.encode()).digest() if password else None
        self.sessions: OrderedDict[str, float] = OrderedDict()
        self.failures: OrderedDict[str, deque] = OrderedDict()
        self.total_failures = deque(maxlen=50)

    @staticmethod
    def digest(token: str) -> str:
        return hashlib.sha256(token.encode()).hexdigest()

    def authenticated(self, token: str | None) -> bool:
        if not token or len(token) > 128:
            return False
        key = self.digest(token)
        expires = self.sessions.get(key, 0)
        if expires <= time.monotonic():
            self.sessions.pop(key, None)
            return False
        return True

    def login(self, password: str, address: str) -> str:
        if self.password_digest is None:
            raise HTTPException(503, "Member access is not configured yet.")
        now = time.monotonic()
        failures = self.failures.setdefault(address, deque(maxlen=5))
        while failures and failures[0] <= now - 600:
            failures.popleft()
        while self.total_failures and self.total_failures[0] <= now - 600:
            self.total_failures.popleft()
        if len(failures) >= 5 or len(self.total_failures) >= 50:
            raise HTTPException(429, "Too many attempts. Please try again in 10 minutes.", headers={"Retry-After": "600"})
        if not hmac.compare_digest(hashlib.sha256(password.encode()).digest(), self.password_digest):
            failures.append(now)
            self.total_failures.append(now)
            if len(self.failures) > 1024:
                self.failures.popitem(last=False)
            raise HTTPException(401, "Incorrect password. Please try again.")
        self.failures.pop(address, None)
        return self.issue_token(now)

    def issue_token(self, now: float) -> str:
        for key, expires in list(self.sessions.items()):
            if expires <= now:
                self.sessions.pop(key)
        if len(self.sessions) >= 256:
            self.sessions.popitem(last=False)
        token = secrets.token_urlsafe(32)
        self.sessions[self.digest(token)] = now + SESSION_SECONDS
        return token

    def logout(self, token: str | None) -> None:
        if token:
            self.sessions.pop(self.digest(token), None)


class SignedMemberGate(MemberGate):
    """Bounded-lifetime cookies shared across stateless Vercel instances.

    Logout clears the browser cookie. A copied token remains valid until expiry;
    rotating MEMBER_PASSWORD invalidates all tokens across all instances.
    Failed-attempt limits are per instance and reset on cold starts.
    """
    def __init__(self, password: str):
        super().__init__(password)
        self.signing_key = hmac.digest(password.encode(), b"mom-reviewer/member-session/v1", "sha256")

    def issue_token(self, now: float) -> str:
        payload = f"{int(time.time()) + SESSION_SECONDS}.{secrets.token_urlsafe(16)}"
        signature = hmac.new(self.signing_key, payload.encode(), "sha256").hexdigest()
        return f"{payload}.{signature}"

    def authenticated(self, token: str | None) -> bool:
        if not self.password_digest or not token or len(token) > 128:
            return False
        try:
            expires, nonce, signature = token.split(".")
            expected = hmac.new(self.signing_key, f"{expires}.{nonce}".encode(), "sha256").hexdigest()
            now = int(time.time())
            return (len(nonce) == 22 and now < int(expires) <= now + SESSION_SECONDS
                    and hmac.compare_digest(signature, expected))
        except (ValueError, TypeError):
            return False

    def logout(self, token: str | None) -> None:
        # There is deliberately no cross-instance session database.
        pass


class LoginInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    password: str = Field(min_length=1, max_length=1024)


router = APIRouter(prefix="/auth")


@router.post("/login")
async def login(body: LoginInput, request: Request, response: Response):
    gate = request.app.state.member_gate
    token = gate.login(body.password, request.client.host if request.client else "unknown")
    gate.logout(request.cookies.get(COOKIE))
    response.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, httponly=True,
                        secure=request.app.state.settings.production, samesite="strict", path="/")
    return {"authenticated": True, "max_upload_bytes": request.app.state.settings.max_upload_bytes}


@router.get("/session")
async def session(request: Request):
    authenticated = request.app.state.member_gate.authenticated(request.cookies.get(COOKIE))
    return {"authenticated": authenticated,
            **({"max_upload_bytes": request.app.state.settings.max_upload_bytes} if authenticated else {})}


@router.post("/logout")
async def logout(request: Request, response: Response):
    request.app.state.member_gate.logout(request.cookies.get(COOKIE))
    response.delete_cookie(COOKIE, path="/", httponly=True,
                           secure=request.app.state.settings.production, samesite="strict")
    return {"authenticated": False}
