"""
System Endpoints
================

Mounted at: ``/api/v1/`` (no prefix beyond the v1 router)
Backed by : ``app.services.store`` (reads Parquet files, no DB writes)

Routes
------
- ``GET /api/v1/health``  — simple liveness probe (used by Docker/k8s).
- ``GET /api/v1/stats``   — aggregate dashboard counts across all projects.

Caller chain
------------
::

    Frontend Dashboard / health check scripts
       │  GET /api/v1/health   → health_check()
       │  GET /api/v1/stats    → get_stats()
       ↓
    store.list_projects(), store.count_assets(), store.count_annotations_for_project()
       ↓
    <DATA_DIR>/projects.parquet, assets.parquet, annotations/<project_id>/*.parquet
"""
from fastapi import APIRouter
from pathlib import Path

from app.services import store
from app.config import settings

router = APIRouter(tags=["System"])


@router.get("/health")
def health_check():
    """
    Liveness probe — confirms the API server is running.

    GET /api/v1/health

    Called by
    ---------
    - Docker / Kubernetes health checks.
    - Frontend startup check to confirm backend is reachable.

    Returns
    -------
    dict
        ``{status, service, storage, data_dir}``
    """
    return {
        "status":  "OK",
        "service": "IntelliLabel API",
        "storage": "parquet",
        "data_dir": settings.DATA_DIR,
    }


@router.get("/stats")
def get_stats():
    """
    Return aggregate counts for the dashboard.

    GET /api/v1/stats

    Called by
    ---------
    - Frontend dashboard widgets showing project/asset/annotation totals.

    Computed from
    -------------
    - ``store.list_projects()``                    → total_projects
    - ``store.count_assets(pid)``                  → total_assets, annotated_assets, pending_assets
    - ``store.count_annotations_for_project(pid)`` → total_annotations
    - ``project["annotation_type"]``               → annotation_types breakdown

    Returns
    -------
    dict
        ::

            {
                "total_projects":    int,
                "total_assets":      int,
                "total_annotations": int,
                "annotated_assets":  int,
                "pending_assets":    int,
                "annotation_types":  {"image": int, "video": int, ...}
            }
    """
    projects = store.list_projects(skip=0, limit=10_000)
    total_projects = len(projects)

    # Aggregate asset + annotation counts
    total_assets     = 0
    annotated_assets = 0
    pending_assets   = 0
    total_annotations = 0
    type_counts: dict = {}

    for p in projects:
        pid = p["id"]
        total, annotated = store.count_assets(pid)
        total_assets     += total
        annotated_assets += annotated
        pending_assets   += (total - annotated)
        total_annotations += store.count_annotations_for_project(pid)

        atype = p.get("annotation_type", "image")
        type_counts[atype] = type_counts.get(atype, 0) + 1

    return {
        "total_projects":    total_projects,
        "total_assets":      total_assets,
        "total_annotations": total_annotations,
        "annotated_assets":  annotated_assets,
        "pending_assets":    pending_assets,
        "annotation_types":  type_counts,
    }
