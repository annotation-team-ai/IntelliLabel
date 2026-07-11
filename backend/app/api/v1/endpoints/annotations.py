"""
Annotation CRUD Endpoints
=========================

Mounted at: `/api/v1/annotations/`
Backed by : `app.services.store` (Parquet files, no DB)
"""
from fastapi import APIRouter, HTTPException, status
from typing import List

from app.services import store

router = APIRouter(prefix="/annotations", tags=["Annotations"])

def _resolve(asset_id: str, project_id: str = "") -> tuple[dict, str]:
    """Return (asset, project_id) or raise 404."""
    if asset_id == "frame" and project_id:
        return {"id": "frame", "project_id": project_id}, project_id

    asset = store.get_asset(asset_id)
    if not asset:
        raise HTTPException(status_code=404, detail="Asset not found")
    return asset, asset["project_id"]

@router.get("/asset/{asset_id}")
def list_annotations(asset_id: str, project_id: str = ""):
    asset, resolved_project_id = _resolve(asset_id, project_id)
    return store.list_annotations(resolved_project_id, asset_id)

@router.post("/", status_code=201)
def create_annotation(payload: dict):
    asset_id = str(payload.get("asset_id", ""))
    project_id = str(payload.get("project_id", ""))
    if not asset_id:
        raise HTTPException(status_code=422, detail="asset_id is required")
    asset, resolved_project_id = _resolve(asset_id, project_id)
    ann = store.create_annotation(resolved_project_id, payload)
    
    if asset_id != "frame":
        store.update_asset_status(asset_id, "annotated")
    return ann

@router.put("/{annotation_id}")
def update_annotation(annotation_id: str, payload: dict):
    asset_id = str(payload.get("asset_id", ""))
    project_id = str(payload.get("project_id", ""))
    if not asset_id:
        raise HTTPException(status_code=422, detail="asset_id is required")
    asset, resolved_project_id = _resolve(asset_id, project_id)
    result = store.update_annotation(resolved_project_id, asset_id, annotation_id, payload)
    if result is None:
        raise HTTPException(status_code=404, detail="Annotation not found")
    return result

@router.delete("/{annotation_id}", status_code=204)
def delete_annotation(annotation_id: str, asset_id: str, project_id: str = ""):
    asset, resolved_project_id = _resolve(asset_id, project_id)
    found = store.delete_annotation(resolved_project_id, asset_id, annotation_id)
    if not found:
        raise HTTPException(status_code=404, detail="Annotation not found")
    remaining = store.list_annotations(resolved_project_id, asset_id)
    if not remaining and asset_id != "frame":
        store.update_asset_status(asset_id, "pending")

@router.post("/bulk", status_code=201)
def bulk_create_annotations(payload: List[dict]):
    if not payload:
        return []
    asset_id = str(payload[0].get("asset_id", ""))
    project_id = str(payload[0].get("project_id", ""))
    if not asset_id:
        raise HTTPException(status_code=422, detail="asset_id is required")
    asset, resolved_project_id = _resolve(asset_id, project_id)
    result = store.bulk_create_annotations(resolved_project_id, payload)
    if asset_id != "frame":
        store.update_asset_status(asset_id, "annotated" if result else "pending")
    return result
