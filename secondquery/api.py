"""Local-only HTTP boundary. No patient, audit, SQL, file or history endpoints."""

from __future__ import annotations

import json
import threading
from decimal import Decimal, InvalidOperation
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .history_test import history_test
from .query import Question
from .study import Study, demonstration

STATIC = Path(__file__).with_name("static")
# The browser needs only these files. Never expose an entire directory, even
# when the trusted operator accidentally stores something under static/.
PUBLIC_ASSETS = frozenset(
    {
        "index.html",
        "app.js",
        "styles.css",
        "mark.svg",
        "chevron.svg",
        "fonts/ibm-plex-mono-latin-500-normal.woff2",
        "fonts/instrument-sans-latin-wght-normal.woff2",
        "fonts/ibm-plex-mono-LICENSE.txt",
        "fonts/instrument-sans-LICENSE.txt",
    }
)
SINGLE_HEADERS = (
    "host",
    "origin",
    "sec-fetch-site",
    "sec-fetch-user",
    "sec-fetch-mode",
    "sec-fetch-dest",
    "content-type",
    "content-encoding",
    "content-length",
)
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


def _allowed_site(request: Request) -> bool:
    site = request.headers.get("sec-fetch-site")
    if site in (None, "none", "same-site", "same-origin"):
        return True
    # A user can follow the README link to the home page. This does not grant
    # access to the API, embedded documents or background requests.
    return (
        site == "cross-site"
        and request.method == "GET"
        and request.scope["path"] == "/"
        and request.headers.get("sec-fetch-mode") == "navigate"
        and request.headers.get("sec-fetch-dest") == "document"
        and request.headers.get("sec-fetch-user") == "?1"
    )


async def read_request(request: Request) -> dict:
    media_type, _, params = request.headers.get("content-type", "").lower().partition(";")
    if media_type.strip() != "application/json" or params.strip() not in (
        "",
        "charset=utf-8",
        'charset="utf-8"',
    ):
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
        if (
            request.scope.get("query_string")
            or any(len(request.headers.getlist(h)) > 1 for h in SINGLE_HEADERS)
            or (origin is not None and origin != f"http://{request.headers.get('host')}")
            or not _allowed_site(request)
            or request.headers.get("content-encoding", "identity").lower() != "identity"
        ):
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

    @app.api_route("/static/{asset:path}", methods=["GET", "HEAD"])
    def public_file(asset: str):
        if asset not in PUBLIC_ASSETS:
            raise HTTPException(status_code=404)
        path = STATIC / asset
        if path.resolve() != STATIC.resolve() / asset or not path.is_file():
            raise HTTPException(status_code=404)
        return FileResponse(path)

    @app.get("/")
    def home():
        return public_file("index.html")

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

    return app
