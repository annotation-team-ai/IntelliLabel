"""
API v1 Router
=============

Creates a single ``api_router`` (``fastapi.APIRouter``) and wires in every
resource-specific sub-router.  This is the *only* aggregation point for
API v1 routes.

Imported by
-----------
``app.main`` calls::

    from app.api.v1.router import api_router
    app.include_router(api_router, prefix="/api/v1")

This means every route in this file is reachable under ``/api/v1/<path>``.

Route summary
-------------
- /api/v1/health            → system.router
- /api/v1/stats             → system.router
- /api/v1/projects/…        → projects.router
- /api/v1/assets/…          → assets.router
- /api/v1/annotations/…     → annotations.router
- /api/v1/workspace/…       → workspace.router
"""
from fastapi import APIRouter
from app.api.v1.endpoints import projects, assets, annotations, system, workspace

api_router = APIRouter()

api_router.include_router(system.router)
api_router.include_router(projects.router)
api_router.include_router(assets.router)
api_router.include_router(annotations.router)
api_router.include_router(workspace.router)
