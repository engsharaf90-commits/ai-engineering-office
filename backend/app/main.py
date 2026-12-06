"""FastAPI application entry point."""
from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routers import bridge as bridge_api, business, core, platform, work
from app.core.config import get_settings

settings = get_settings()
logging.basicConfig(level=logging.INFO)
log = logging.getLogger("aieo")

if settings.environment == "production" and settings.production_problems():
    raise RuntimeError("Refusing to start in production: " + "; ".join(settings.production_problems()))
for _p in settings.production_problems():
    log.warning("SECURITY (ok for local use, fix before exposing to a network): %s", _p)

app = FastAPI(title=settings.app_name, version="1.0.0", docs_url="/api/docs", openapi_url="/api/openapi.json")
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origin_list, allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"])


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    return response


@app.exception_handler(ValueError)
async def value_error(_: Request, exc: ValueError):
    return JSONResponse(status_code=400, content={"detail": str(exc)})


for r in (core.router, work.router, business.router, platform.router, bridge_api.router):
    app.include_router(r, prefix="/api")

# Register approval executors.
from app.services import handlers  # noqa: E402,F401
