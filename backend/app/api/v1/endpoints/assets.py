"""
Asset Endpoints
===============

Mounted at: ``/api/v1/assets/``
Backed by : ``app.services.store`` (assets.parquet) + local filesystem (UPLOAD_DIR)

What is an Asset?
-----------------
An asset is a single media file (image, video, or audio) that belongs to one
project.  Assets are uploaded to disk and their metadata (path, size, MIME type
etc.) is stored in ``<DATA_DIR>/assets.parquet``.

File storage path
-----------------
Uploaded files are saved to::

    <UPLOAD_DIR>/<project_id>/<random_uuid><original_extension>

Served as static files at::

    /uploads/<project_id>/<filename>

(``main.py`` mounts ``UPLOAD_DIR`` at ``/uploads`` via FastAPI ``StaticFiles``.)

Caller chain
------------
::

    Frontend (App.tsx / project page)
       │  POST /api/v1/assets/upload/{project_id}  → upload_assets()
       │  GET  /api/v1/assets/project/{project_id} → list_assets()
       │  GET  /api/v1/assets/{asset_id}            → get_asset()
       │  DELETE /api/v1/assets/{asset_id}          → delete_asset()
       ↓
    store.py → <DATA_DIR>/assets.parquet
"""
import os
import shutil
import uuid
from fastapi import APIRouter, HTTPException, UploadFile, File, status
from typing import List

from app.services import store
from app.config import settings

router = APIRouter(prefix="/assets", tags=["Assets"])

ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp", "image/tiff", "image/bmp"}
ALLOWED_VIDEO_TYPES = {"video/mp4", "video/avi", "video/mov", "video/webm"}
ALLOWED_AUDIO_TYPES = {"audio/mpeg", "audio/wav", "audio/ogg", "audio/flac"}


@router.post("/upload/{project_id}", status_code=201)
async def upload_assets(
    project_id: str,
    files: List[UploadFile] = File(...),
):
    """
    Upload one or more media files into a project.

    POST /api/v1/assets/upload/{project_id}
    Content-Type: multipart/form-data
    Form field: ``files`` (one or many UploadFile)

    Called by
    ---------
    - Frontend "Upload" button on the project assets page.

    For each file
    -------------
    1. Generates a UUID-based unique filename to avoid collisions.
    2. Saves the file to ``<UPLOAD_DIR>/<project_id>/<unique_name>``.
    3. Calls ``store.create_asset()`` to persist the metadata row
       in ``<DATA_DIR>/assets.parquet`` with status ``"pending"``.

    Returns
    -------
    list[dict]
        List of newly created asset rows (one per uploaded file).
    """
    if not store.get_project(project_id):
        raise HTTPException(status_code=404, detail="Project not found")

    project_upload_dir = os.path.join(settings.UPLOAD_DIR, project_id)
    os.makedirs(project_upload_dir, exist_ok=True)

    created = []
    for file in files:
        ext = os.path.splitext(file.filename or "")[-1]
        unique_name = f"{uuid.uuid4().hex}{ext}"
        file_path = os.path.join(project_upload_dir, unique_name)

        with open(file_path, "wb") as f:
            shutil.copyfileobj(file.file, f)

        file_size = os.path.getsize(file_path)
        asset = store.create_asset({
            "project_id":    project_id,
            "filename":      unique_name,
            "original_name": file.filename or unique_name,
            "file_path":     file_path,
            "file_size":     file_size,
            "mime_type":     file.content_type or "application/octet-stream",
        })
        created.append(asset)

    return created


@router.get("/project/{project_id}")
def list_assets(project_id: str, skip: int = 0, limit: int = 50):
    """
    List all assets (files) belonging to a project.

    GET /api/v1/assets/project/{project_id}?skip=0&limit=50

    Called by
    ---------
    - Frontend project detail page to render the asset grid.

    Returns
    -------
    list[dict]
        Asset rows ordered by insertion time (as stored in Parquet).
    """
    if not store.get_project(project_id):
        raise HTTPException(status_code=404, detail="Project not found")
    return store.list_assets(project_id, skip, limit)


@router.get("/{asset_id}")
def get_asset(asset_id: str):
    """
    Retrieve a single asset by ID.

    GET /api/v1/assets/{asset_id}

    Called by
    ---------
    - Annotation canvas — to resolve asset metadata (width, height, file_path)
      before rendering the image.

    Returns
    -------
    dict
        The asset row, or raises 404 if not found.
    """
    asset = store.get_asset(asset_id)
    if not asset:
        raise HTTPException(status_code=404, detail="Asset not found")
    return asset


@router.delete("/{asset_id}", status_code=204)
def delete_asset(asset_id: str):
    """
    Delete an asset and its file from disk.

    DELETE /api/v1/assets/{asset_id}

    Called by
    ---------
    - Frontend trash button on an asset card.

    Side effects
    ------------
    1. Removes the asset row from ``<DATA_DIR>/assets.parquet``.
    2. Deletes the physical file from ``<UPLOAD_DIR>/<project_id>/<filename>``
       if it still exists on disk.

    Note: Orphaned annotation Parquet files for this asset are *not* deleted
    here (they contain the project_id path, which we don't pass to this
    endpoint).  Clean them up manually or via a future background task.
    """
    asset = store.delete_asset(asset_id)
    if not asset:
        raise HTTPException(status_code=404, detail="Asset not found")
    if os.path.exists(asset["file_path"]):
        os.remove(asset["file_path"])
