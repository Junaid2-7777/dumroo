"""Local-only HTTP boundary. No patient, audit, SQL, file or history endpoints."""

from __future__ import annotations

import json
import threading
from decimal import Decimal, InvalidOperation
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .history_test import history_test
from .query import Question
from .study import Study, demonstration

STATIC = Path(__file__).with_name("static")
LIMIT = 2048
POLICY = (
    "default-src 'self'; connect-src 'self'; img-src 'self'; script-src 'self'; "
    "style-src 'self'; font-src 'self'; object-src 'none'; base-uri 'none'; "
    "frame-ancestors 'none'; form-action 'none'"
)


def invalid():
    return JSONResponse({"status": "invalid"}, status_code=400)


def unavailable():
    return JSONResponse({"status": "unavailable"}, status_code=503)


def _unique(pairs):
    values = dict(pairs)
    if len(values) != len(pairs):
        raise ValueError("Duplicate field")
    return values


async def read_request(request: Request) -> dict:
    content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if content_type != "application/json" or request.query_params:
        raise ValueError("Expected JSON")
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > LIMIT:
            raise ValueError("Body limit")
        data.extend(chunk)
    result = json.loads(data.decode("utf-8"), parse_float=Decimal, object_pairs_hook=_unique)
    if not isinstance(result, dict):
        raise ValueError("Expected object")
    return result


def create_app(study: Study, source: Path) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, redirect_slashes=False)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    lab_lock = threading.Lock()

    @app.middleware("http")
    async def protect(request, call_next):
        origin = request.headers.get("origin")
        if origin and origin != f"http://{request.headers.get('host')}":
            response = invalid()
        elif request.headers.get("sec-fetch-site") == "cross-site":
            response = invalid()
        else:
            try:
                response = await call_next(request)
            except Exception:
                # No validation payloads, exception messages, paths or source lines.
                response = unavailable()
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "Content-Security-Policy": POLICY,
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
                "Cross-Origin-Resource-Policy": "same-origin",
            }
        )
        return response

    @app.get("/")
    def home():
        return FileResponse(STATIC / "index.html")

    @app.get("/api/study")
    def describe():
        return study.describe()

    @app.post("/api/count")
    async def count(request: Request):
        try:
            question = Question.model_validate(await read_request(request))
        except (ValueError, RecursionError, InvalidOperation):
            return invalid()
        return await run_in_threadpool(study.count, question)

    def isolated_demo(run):
        with lab_lock:
            return run(source)

    async def run_demo(request, run):
        try:
            if await read_request(request):
                return invalid()
        except (ValueError, RecursionError, InvalidOperation):
            return invalid()
        return await run_in_threadpool(isolated_demo, run)

    @app.post("/api/demo")
    async def demo(request: Request):
        return await run_demo(request, demonstration)

    @app.post("/api/history-test")
    async def compare(request: Request):
        return await run_demo(request, history_test)

    app.mount("/static", StaticFiles(directory=STATIC))
    return app
