from __future__ import annotations

import logging
import uuid
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

log = logging.getLogger("oncointerpret")


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, details: Any = None):
        super().__init__(message)
        self.status, self.code, self.message, self.details = status, code, message, details


def NotFound(what: str = "resource") -> ApiError:  # noqa: N802
    # 404 (not 403) for objects outside the caller's projects: existence is not disclosed
    return ApiError(404, "NOT_FOUND", f"{what} not found")


def Forbidden(msg: str = "You do not have permission for this action") -> ApiError:  # noqa: N802
    return ApiError(403, "FORBIDDEN", msg)


def envelope(request: Request, status: int, code: str, message: str, details: Any = None) -> JSONResponse:
    rid = getattr(request.state, "request_id", None)
    body: dict[str, Any] = {"error": {"code": code, "message": message, "request_id": rid}}
    if details is not None:
        body["error"]["details"] = details
    return JSONResponse(status_code=status, content=body, headers={"X-Request-ID": rid or ""})


def install(app: FastAPI) -> None:
    @app.middleware("http")
    async def request_id_mw(request: Request, call_next):  # type: ignore[no-untyped-def]
        request.state.request_id = uuid.uuid4().hex
        resp = await call_next(request)
        resp.headers["X-Request-ID"] = request.state.request_id
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Cache-Control", "no-store")
        return resp

    @app.exception_handler(ApiError)
    async def _api(request: Request, exc: ApiError):  # type: ignore[no-untyped-def]
        return envelope(request, exc.status, exc.code, exc.message, exc.details)

    @app.exception_handler(RequestValidationError)
    async def _val(request: Request, exc: RequestValidationError):  # type: ignore[no-untyped-def]
        msgs = [f"{'.'.join(str(x) for x in e['loc'][1:])}: {e['msg']}" if len(e["loc"]) > 1 else e["msg"] for e in exc.errors()]
        return envelope(request, 422, "VALIDATION_ERROR", "; ".join(msgs)[:500])

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: HTTPException):  # type: ignore[no-untyped-def]
        return envelope(request, exc.status_code, f"HTTP_{exc.status_code}", str(exc.detail))

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception):  # type: ignore[no-untyped-def]
        log.exception("unhandled error request_id=%s", getattr(request.state, "request_id", None))
        return envelope(request, 500, "INTERNAL_ERROR", "Internal server error")  # no stack traces or internals to clients
