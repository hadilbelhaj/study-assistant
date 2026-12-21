"""Protect the UI and API with a verified account or a temporary invitation."""

import sqlite3
from pathlib import Path

from fastapi import APIRouter, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from redis import RedisError
from starlette.concurrency import run_in_threadpool
from starlette.middleware.base import RequestResponseEndpoint

from rag_study_assistant import accounts, invitations, verification_email
from rag_study_assistant.history import ChatNotFound, StaleAnswer

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"
COOKIE = "__Host-study-session"
PUBLIC_GET = {"/health/live", "/style.css", "/login.js", "/auth/options"}
LOGIN = "/auth/login"
PUBLIC_POST = {LOGIN, "/auth/register", "/auth/verify", "/auth/sign-in"}
router = APIRouter()


def _error(status: int, message: str) -> JSONResponse:
    return JSONResponse({"detail": message}, status_code=status)


async def _dispatch(request: Request, call_next: RequestResponseEndpoint) -> Response:
    path = request.url.path
    if request.method in {"GET", "HEAD"}:
        if path in PUBLIC_GET:
            return await call_next(request)
    else:
        # Reject cross-site forms and simple browser requests, including login CSRF.
        site = request.headers.get("sec-fetch-site")
        content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
        if site not in {None, "same-origin"} or content_type != "application/json":
            return _error(403, "Use a same-origin JSON request.")
        if path in PUBLIC_POST and request.method == "POST":
            return await call_next(request)

    token = request.cookies.get(COOKIE, "")
    state = request.app.state
    request.state.user_id = None
    if token.startswith("u."):
        session = await run_in_threadpool(
            accounts.session, state.auth_db, state.database_path, token
        )
        sid, request.state.user_id = session or (None, None)
    else:
        sid = await run_in_threadpool(invitations.session_id, state.auth_db, token)
    if not sid:
        if path in {"/", "/index.html"} and request.method in {"GET", "HEAD"}:
            return FileResponse(FRONTEND_DIR / "login.html")
        return _error(401, "Sign in to continue.")
    request.state.session_id = sid
    return await call_next(request)


async def protect(request: Request, call_next: RequestResponseEndpoint) -> Response:
    try:
        response = await _dispatch(request, call_next)
    except ChatNotFound:
        response = _error(404, "Conversation not found or expired.")
    except StaleAnswer:
        response = _error(409, "This conversation changed. Reopen it to continue.")
    except accounts.RateLimited:
        response = _error(429, "Too many attempts. Please try again later.")
    except accounts.AlreadyRegistered:
        response = _error(409, "This email already has an account. Sign in instead.")
    except verification_email.DeliveryError:
        response = _error(503, "Email delivery failed. Please try again later.")
    except (RedisError, sqlite3.Error):
        response = _error(503, "Service temporarily unavailable.")
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


class Invitation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(max_length=254)
    code: str = Field(max_length=128)


class Signup(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(max_length=254)

    @field_validator("email")
    @classmethod
    def normalize(cls, value: str) -> str:
        value = value.strip()
        if not verification_email.valid_address(value):
            raise ValueError("Invalid address")
        return value.lower()


class Credentials(Signup):
    password: str = Field(min_length=1, max_length=128, repr=False)


class Verification(Credentials):
    ticket: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$", repr=False)
    code: str = Field(pattern=r"^[0-9]{6}$", repr=False)
    display_name: str = Field(min_length=1, max_length=60)
    password: str = Field(min_length=15, max_length=128, repr=False)

    @field_validator("display_name")
    @classmethod
    def clean_name(cls, name: str) -> str:
        if not name.strip() or not name.isprintable():
            raise ValueError("Invalid name")
        return name.strip()


async def _read[T: BaseModel](request: Request, model: type[T]) -> T | Response:
    # Bound anonymous input and avoid echoing codes in validation errors.
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > 2048:
            return _error(413, "Request too large.")
        body.extend(chunk)
    try:
        return model.model_validate_json(body)
    except ValidationError:
        return _error(400, "Check the form fields and try again.")


@router.get("/auth/options", include_in_schema=False)
def options() -> dict[str, bool]:
    return {"signup": accounts.signup_enabled()}


@router.post("/auth/register", include_in_schema=False)
async def register(request: Request) -> Response:
    if not accounts.signup_enabled():
        return _error(403, "Registration is currently closed.")
    data = await _read(request, Signup)
    if isinstance(data, Response):
        return data
    ticket = await run_in_threadpool(accounts.request_code, request.app.state.auth_db, data.email)
    return JSONResponse({"ticket": ticket}, status_code=202)


@router.post("/auth/verify", include_in_schema=False)
async def verify(request: Request) -> Response:
    if not accounts.signup_enabled():
        return _error(403, "Registration is currently closed.")
    data = await _read(request, Verification)
    if isinstance(data, Response):
        return data
    state = request.app.state
    token = await run_in_threadpool(
        accounts.register,
        state.auth_db,
        state.database_path,
        data.email,
        data.ticket,
        data.code,
        data.display_name,
        data.password,
    )
    if not token:
        return _error(401, "Invalid or expired code. Use the latest code in the same tab.")
    return _signed_in(token)


@router.post("/auth/sign-in", include_in_schema=False)
async def sign_in(request: Request) -> Response:
    data = await _read(request, Credentials)
    if isinstance(data, Response):
        return data
    state = request.app.state
    token = await run_in_threadpool(
        accounts.sign_in, state.auth_db, state.database_path, data.email, data.password
    )
    if not token:
        return _error(401, "Invalid email or password.")
    return _signed_in(token)


@router.post(LOGIN, include_in_schema=False)
async def login(request: Request) -> Response:
    data = await _read(request, Invitation)
    if isinstance(data, Response):
        return data
    token = await run_in_threadpool(
        invitations.redeem, request.app.state.auth_db, data.email, data.code
    )
    if not token:
        return _error(401, "Invalid or expired invitation.")
    return _signed_in(token)


def _signed_in(token: str) -> Response:
    response = Response(status_code=204)
    response.set_cookie(
        COOKIE,
        token,
        max_age=invitations.SESSION_SECONDS,
        path="/",
        secure=True,
        httponly=True,
        samesite="strict",
    )
    return response


@router.post("/auth/logout", include_in_schema=False)
def logout(request: Request) -> Response:
    invitations.logout(request.app.state.auth_db, request.state.session_id)
    response = Response(status_code=204)
    response.delete_cookie(COOKIE, path="/", secure=True, httponly=True, samesite="strict")
    return response
