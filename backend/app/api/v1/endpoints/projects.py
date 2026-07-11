"""
Project Endpoints
=================

Mounted at: ``/api/v1/projects/``
Backed by : ``app.services.store`` (projects.parquet + assets.parquet)

What is a Project?
------------------
A project is a named collection of media assets that share the same
annotation type (e.g. ``"image"`` or ``"video"``) and export format.
Project metadata is persisted in ``<DATA_DIR>/projects.parquet``.

Label source
------------
Labels are **not** stored per-project.  The global ``backend/labels.json``
file is the single source of truth.  It is read by ``store.list_labels()``
and served via ``GET /api/v1/projects/labels``.

Caller chain
------------
::

    Frontend (App.tsx / project list page)
       │  GET    /api/v1/projects/labels     → get_labels()
       │  GET    /api/v1/projects/           → list_projects()
       │  POST   /api/v1/projects/           → create_project()
       │  GET    /api/v1/projects/{id}       → get_project()
       │  PATCH  /api/v1/projects/{id}       → update_project()
       │  DELETE /api/v1/projects/{id}       → delete_project()
       ↓
    store.py → <DATA_DIR>/projects.parquet
"""
from fastapi import APIRouter, HTTPException, status
from typing import List, Optional
from pydantic import BaseModel, Field

from app.services import store

router = APIRouter(prefix="/projects", tags=["Projects"])


# ── Request schemas ───────────────────────────────────────────────────────────

class ProjectCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    description: str = ""
    annotation_type: str = "image"
    export_format: str = "COCO"


class ProjectUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    status: Optional[str] = None
    export_format: Optional[str] = None


# ── Global labels (read from backend/labels.json) ─────────────────────────────

# ── Global labels (read from backend/labels.json) ———————————————————————————

@router.get("/labels")
def get_labels():
    """
    Return the global list of label class names.

    GET /api/v1/projects/labels

    Source
    ------
    ``backend/labels.json`` — a plain JSON array of strings, e.g.::

        ["car", "person", "building"]

    Edit this file manually to add or remove label classes.
    The file is read fresh on every request (no caching), so changes
    take effect immediately without restarting the server.

    Called by
    ---------
    - Frontend on page load to populate the label-picker dropdown /
      search box in the annotation canvas.

    Returns
    -------
    list[str]
        Ordered list of label name strings.
    """
    return store.list_labels()


# ── Projects ──────────────────────────────────────────────────────────────────

@router.get("/")
def list_projects(skip: int = 0, limit: int = 100):
    """
    Return a paginated list of all projects with asset counts.

    GET /api/v1/projects/?skip=0&limit=100

    Called by
    ---------
    - Frontend project list / dashboard page.

    Returns
    -------
    list[dict]
        Each project dict contains the base fields from Parquet plus:
        - ``asset_count``     : total number of assets in the project.
        - ``annotated_count`` : how many assets have status ``"annotated"``.
    """
    projects = store.list_projects(skip, limit)
    result = []
    for p in projects:
        total, annotated = store.count_assets(p["id"])
        result.append({
            **p,
            "asset_count":     total,
            "annotated_count": annotated,
        })
    return result


@router.post("/", status_code=status.HTTP_201_CREATED)
def create_project(payload: ProjectCreate):
    """
    Create a new annotation project.

    POST /api/v1/projects/
    Body: ProjectCreate {name, description, annotation_type, export_format}

    Called by
    ---------
    - Frontend "New Project" form.

    Returns
    -------
    dict
        The newly created project row (with generated UUID and timestamps).
    """
    return store.create_project(payload.model_dump())


@router.get("/{project_id}")
def get_project(project_id: str):
    """
    Return a single project with its asset counts.

    GET /api/v1/projects/{project_id}

    Called by
    ---------
    - Frontend project detail / asset-upload page header.

    Returns
    -------
    dict
        Project row + ``asset_count`` + ``annotated_count``, or 404 if absent.
    """
    p = store.get_project(project_id)
    if not p:
        raise HTTPException(status_code=404, detail="Project not found")
    total, annotated = store.count_assets(project_id)
    return {
        **p,
        "asset_count":     total,
        "annotated_count": annotated,
    }


@router.patch("/{project_id}")
def update_project(project_id: str, payload: ProjectUpdate):
    """
    Partially update a project's metadata.

    PATCH /api/v1/projects/{project_id}
    Body: ProjectUpdate {name?, description?, status?, export_format?}

    Called by
    ---------
    - Frontend project-settings panel.

    Returns
    -------
    dict
        The updated project row, or raises 404 if not found.
    """
    updated = store.update_project(project_id, payload.model_dump(exclude_unset=True))
    if not updated:
        raise HTTPException(status_code=404, detail="Project not found")
    return updated


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(project_id: str):
    """
    Delete a project and all its assets and annotations.

    DELETE /api/v1/projects/{project_id}

    Called by
    ---------
    - Frontend project list — delete action.

    Side effects
    ------------
    1. Removes the project row from ``<DATA_DIR>/projects.parquet``.
    2. Removes all asset rows for this project from ``assets.parquet``.
    3. Removes the annotation directory ``<DATA_DIR>/annotations/<project_id>/``.

    Note: Physical media files in ``<UPLOAD_DIR>/<project_id>/`` are *not*
    deleted here.  Add that cleanup if needed.
    """
    found = store.delete_project(project_id)
    if not found:
        raise HTTPException(status_code=404, detail="Project not found")
