"""
IntelliLabel FastAPI Application
=================================

No database — all data stored as Parquet / JSON files on disk.

Startup sequence (set by ``lifespan``)
---------------------------------------
1. ``ensure_data_dirs()`` — creates ``<DATA_DIR>/`` and ``<DATA_DIR>/annotations/``.
2. ``os.makedirs(UPLOAD_DIR)`` — creates the uploaded-media folder.

Routing
-------
All API endpoints are accessible under ``/api/v1/``::

    /api/v1/health
    /api/v1/stats
    /api/v1/projects/...
    /api/v1/assets/...
    /api/v1/annotations/...
    /api/v1/workspace/...

Static files
------------
Uploaded media (images, videos) are served as static files at ``/uploads/``
if the UPLOAD_DIR exists on startup.

Interactive docs
----------------
- Swagger UI : http://localhost:8000/api/docs
- ReDoc      : http://localhost:8000/api/redoc
"""
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
import os

from app.api.v1.router import api_router
from app.config import settings
from app.services.store import ensure_data_dirs


# ── Lifespan (startup / shutdown) ─────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    FastAPI lifespan context manager — runs once at startup and shutdown.

    Startup (``yield`` is the dividing line)
    ----------------------------------------
    1. Calls ``ensure_data_dirs()`` (store.py) to create:
       - ``<DATA_DIR>/``
       - ``<DATA_DIR>/annotations/``
    2. Creates ``<UPLOAD_DIR>/`` for uploaded media files.

    Shutdown
    --------
    Nothing special — file handles are already closed between requests.
    """
    # Ensure all data directories exist on startup
    ensure_data_dirs()
    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
    yield


# ── FastAPI App ────────────────────────────────────────────────────────────────
app = FastAPI(
    title="IntelliLabel API",
    description="Cross-Platform AI Annotation Tool Backend (file-based, no DB)",
    version="2.0.0",
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    lifespan=lifespan,
)

# ── CORS ──────────────────────────────────────────────────────────────────────
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Routers ───────────────────────────────────────────────────────────────────
app.include_router(api_router, prefix="/api/v1")

# ── Static files (uploaded images/videos) ─────────────────────────────────────
if os.path.exists(settings.UPLOAD_DIR):
    app.mount("/uploads", StaticFiles(directory=settings.UPLOAD_DIR), name="uploads")


# ── Root health ───────────────────────────────────────────────────────────────
@app.get("/")
def root():
    """
    Root health probe — quick sanity check that the server is answering.

    GET /

    Returns
    -------
    dict
        ``{status, app, version, storage}``
    """
    return {"status": "healthy", "app": "IntelliLabel API", "version": "2.0.0", "storage": "parquet"}