"""
IntelliLabel File Store
=======================
Zero-database persistence. Everything is stored as Parquet or JSON files.

Directory layout (all rooted at DATA_DIR from settings):

  <DATA_DIR>/
    projects.parquet          ← all projects
    assets.parquet            ← all assets (file metadata)
    annotations/
      <project_id>/
        <asset_id>.parquet    ← one Parquet file per asset

Label classes are read from a single global file that the user edits manually:
  backend/labels.json         ← list of label name strings, e.g. ["car", "person"]

Parquet is preferred for tabular data (snappy-compressed, columnar).
"""
from __future__ import annotations

import json
import os
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

# ── Try pyarrow ───────────────────────────────────────────────────────────────
try:
    import pyarrow as pa
    import pyarrow.parquet as pq
    _PARQUET = True
except ImportError:
    _PARQUET = False

# ── Settings (loaded lazily to avoid circular imports) ────────────────────────
def _data_dir() -> Path:
    """Return the root data directory from settings (or env fallback)."""
    try:
        from app.config import settings
        return Path(settings.DATA_DIR)
    except Exception:
        return Path(os.environ.get("DATA_DIR", "/app/data"))


def _annotations_dir() -> Path:
    """
    Return the directory that holds per-project annotation sub-folders.

    Path: ``<DATA_DIR>/annotations/``

    Each project gets its own sub-directory:
        ``<DATA_DIR>/annotations/<project_id>/``

    Each asset within that project gets one Parquet file:
        ``<DATA_DIR>/annotations/<project_id>/<asset_id>.parquet``
    """
    return _data_dir() / "annotations"


# ──────────────────────────────────────────────────────────────────────────────
# Global labels.json — edited manually by the user
# ──────────────────────────────────────────────────────────────────────────────

# Path: backend/labels.json  (two levels up from this file)
_LABELS_FILE = Path(__file__).parent.parent.parent / "labels.json"


def list_labels() -> list[str]:
    """Return all label names from the global labels.json file."""
    if not _LABELS_FILE.exists():
        return []
    with open(_LABELS_FILE) as f:
        data = json.load(f)
    if not isinstance(data, list):
        return []
    return [str(item) for item in data if item]


# ──────────────────────────────────────────────────────────────────────────────
# Parquet helpers
# ──────────────────────────────────────────────────────────────────────────────

def _utcnow() -> str:
    """Return the current UTC time as an ISO-8601 string (used for created_at / updated_at)."""
    return datetime.now(timezone.utc).isoformat()


def _read_parquet(path: Path) -> list[dict]:
    """
    Read a Parquet file (or JSON fallback) and return rows as a list of dicts.

    Parameters
    ----------
    path : Path
        Absolute path to a ``.parquet`` file.

    Returns
    -------
    list[dict]
        All rows in the file.  Returns ``[]`` if the file does not exist.

    Fallback
    --------
    If ``pyarrow`` is not installed, looks for a sibling ``<name>.json`` file
    and reads that instead.  This allows the system to run without pyarrow in
    development or testing environments.
    """
    if not path.exists():
        return []
    if _PARQUET:
        t = pq.read_table(str(path))
        d = t.to_pydict()
        return [{k: d[k][i] for k in d} for i in range(len(d[next(iter(d))]))]
    # JSON fallback
    json_path = path.with_suffix(".json")
    if json_path.exists():
        with open(json_path) as f:
            return json.load(f)
    return []


def _write_parquet(path: Path, rows: list[dict], schema: "pa.Schema | None" = None) -> None:
    """
    Write *rows* to a Parquet file (or JSON fallback if pyarrow is absent).

    Parameters
    ----------
    path : Path
        Target ``.parquet`` file path (parent directories are created if missing).
    rows : list[dict]
        Rows to write.  If the list is empty the file is **deleted** so that
        empty Parquet tables (which cause schema issues) are never created.
    schema : pa.Schema, optional
        PyArrow schema to enforce column types.  When ``None`` pyarrow infers
        the schema from the first row.

    Called by
    ---------
    All ``create_*``, ``update_*``, and ``delete_*`` functions in this module.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    if _PARQUET:
        if not rows:
            if path.exists():
                path.unlink()
            return
        tbl = pa.Table.from_pylist(rows, schema=schema)
        pq.write_table(tbl, str(path), compression="snappy")
    else:
        # JSON fallback
        json_path = path.with_suffix(".json")
        if not rows:
            if json_path.exists():
                json_path.unlink()
            return
        json_path.parent.mkdir(parents=True, exist_ok=True)
        with open(json_path, "w") as f:
            json.dump(rows, f, indent=2)


# ── Schemas ───────────────────────────────────────────────────────────────────

_PROJECT_SCHEMA = pa.schema([
    pa.field("id",              pa.string()),
    pa.field("name",            pa.string()),
    pa.field("description",     pa.string()),
    pa.field("annotation_type", pa.string()),
    pa.field("status",          pa.string()),
    pa.field("export_format",   pa.string()),
    pa.field("created_at",      pa.string()),
    pa.field("updated_at",      pa.string()),
]) if _PARQUET else None

_ASSET_SCHEMA = pa.schema([
    pa.field("id",            pa.string()),
    pa.field("project_id",    pa.string()),
    pa.field("filename",      pa.string()),
    pa.field("original_name", pa.string()),
    pa.field("file_path",     pa.string()),
    pa.field("file_size",     pa.int64()),
    pa.field("mime_type",     pa.string()),
    pa.field("width",         pa.int64()),
    pa.field("height",        pa.int64()),
    pa.field("duration",      pa.float64()),
    pa.field("status",        pa.string()),
    pa.field("created_at",    pa.string()),
]) if _PARQUET else None

_ANN_SCHEMA = pa.schema([
    pa.field("id",              pa.string()),
    pa.field("asset_id",        pa.string()),
    pa.field("label",           pa.string()),   # label name from labels.json, "" = unlabelled
    pa.field("tool",            pa.string()),
    pa.field("data",            pa.string()),   # JSON-encoded geometry
    pa.field("confidence",      pa.float64()),
    pa.field("is_ai_generated", pa.bool_()),
    pa.field("frame_index",     pa.int64()),    # -1 = None
    pa.field("created_at",      pa.string()),
    pa.field("updated_at",      pa.string()),
]) if _PARQUET else None


# ══════════════════════════════════════════════════════════════════════════════
# Projects
# ══════════════════════════════════════════════════════════════════════════════

def _projects_path() -> Path:
    """
    Absolute path to the projects Parquet file: ``<DATA_DIR>/projects.parquet``.
    """
    return _data_dir() / "projects.parquet"


def list_projects(skip: int = 0, limit: int = 100) -> list[dict]:
    """
    Return a slice of all projects from ``projects.parquet``.

    Called by
    ---------
    - ``projects.list_projects()`` endpoint
    - ``system.get_stats()`` endpoint (with limit=10_000)

    Returns
    -------
    list[dict]
        Projects ordered by insertion time (Parquet row order).
    """
    rows = _read_parquet(_projects_path())
    return rows[skip: skip + limit]


def get_project(project_id: str) -> dict | None:
    """
    Find and return a single project by its UUID.

    Called by
    ---------
    - ``projects.get_project()`` endpoint
    - ``assets.upload_assets()`` and ``assets.list_assets()`` (project-exists guard)

    Returns
    -------
    dict | None
        The project row dict, or ``None`` if not found.
    """
    for p in _read_parquet(_projects_path()):
        if p["id"] == project_id:
            return p
    return None


def create_project(payload: dict) -> dict:
    """
    Insert a new project row into ``projects.parquet``.

    Parameters
    ----------
    payload : dict
        Must contain ``"name"``.  Optional: ``description``, ``annotation_type``,
        ``export_format``.

    Called by
    ---------
    - ``projects.create_project()`` endpoint

    Returns
    -------
    dict
        The full project row including auto-generated ``id``, ``status``,
        ``created_at``, and ``updated_at``.
    """
    now = _utcnow()
    project = {
        "id":              str(uuid.uuid4()),
        "name":            payload["name"],
        "description":     payload.get("description", ""),
        "annotation_type": payload.get("annotation_type", "image"),
        "status":          "active",
        "export_format":   payload.get("export_format", "COCO"),
        "created_at":      now,
        "updated_at":      now,
    }
    rows = _read_parquet(_projects_path())
    rows.append(project)
    _write_parquet(_projects_path(), rows, _PROJECT_SCHEMA)
    return project


def update_project(project_id: str, patch: dict) -> dict | None:
    """
    Apply a partial update to a project and persist it.

    Parameters
    ----------
    project_id : str
        UUID of the project to update.
    patch : dict
        Keys/values to update.  ``None`` values are ignored.

    Called by
    ---------
    - ``projects.update_project()`` endpoint

    Returns
    -------
    dict | None
        The updated project row, or ``None`` if the project was not found.
    """
    rows = _read_parquet(_projects_path())
    updated = None
    for i, p in enumerate(rows):
        if p["id"] == project_id:
            for k, v in patch.items():
                if v is not None:
                    rows[i][k] = v
            rows[i]["updated_at"] = _utcnow()
            updated = rows[i]
            break
    if updated is None:
        return None
    _write_parquet(_projects_path(), rows, _PROJECT_SCHEMA)
    return updated


def delete_project(project_id: str) -> bool:
    """
    Remove a project and cascade-delete its assets and annotations.

    Called by
    ---------
    - ``projects.delete_project()`` endpoint

    Cascade
    -------
    1. Filters the project row from ``projects.parquet``.
    2. Calls ``_delete_assets_for_project()`` to clean ``assets.parquet``.
    3. Calls ``_delete_annotations_for_project()`` to remove the annotation
       directory ``<DATA_DIR>/annotations/<project_id>/``.

    Returns
    -------
    bool
        ``True`` if the project was found and removed, ``False`` otherwise.
    """
    rows = _read_parquet(_projects_path())
    new_rows = [r for r in rows if r["id"] != project_id]
    if len(new_rows) == len(rows):
        return False
    _write_parquet(_projects_path(), new_rows, _PROJECT_SCHEMA)
    # Remove all assets and annotations for this project
    _delete_assets_for_project(project_id)
    _delete_annotations_for_project(project_id)
    return True


# ══════════════════════════════════════════════════════════════════════════════
# Assets
# ══════════════════════════════════════════════════════════════════════════════

def _assets_path() -> Path:
    """
    Absolute path to the assets Parquet file: ``<DATA_DIR>/assets.parquet``.
    """
    return _data_dir() / "assets.parquet"


def list_assets(project_id: str, skip: int = 0, limit: int = 50) -> list[dict]:
    """
    Return paginated assets for a project from ``assets.parquet``.

    Called by
    ---------
    - ``assets.list_assets()`` endpoint

    Returns
    -------
    list[dict]
        Asset rows filtered by ``project_id``.
    """
    rows = [r for r in _read_parquet(_assets_path()) if r["project_id"] == project_id]
    return rows[skip: skip + limit]


def get_asset(asset_id: str) -> dict | None:
    """
    Find and return a single asset by its UUID.

    Called by
    ---------
    - ``annotations._resolve()`` — to find the ``project_id`` needed for the
      Parquet path before reading or writing annotations.
    - ``assets.get_asset()`` endpoint
    - ``assets.upload_assets()`` / ``assets.delete_asset()`` guards.

    Returns
    -------
    dict | None
        The asset row dict, or ``None`` if not found.
    """
    for a in _read_parquet(_assets_path()):
        if a["id"] == asset_id:
            return a
    return None


def create_asset(payload: dict) -> dict:
    """
    Insert a new asset row into ``assets.parquet``.

    Parameters
    ----------
    payload : dict
        Must contain: ``project_id``, ``filename``, ``original_name``,
        ``file_path``.  Optional: ``file_size``, ``mime_type``, ``width``,
        ``height``, ``duration``.

    Called by
    ---------
    - ``assets.upload_assets()`` endpoint (once per uploaded file).

    Returns
    -------
    dict
        The full asset row including auto-generated ``id`` and ``created_at``.
        Initial ``status`` is ``"pending"``.
    """
    now = _utcnow()
    asset = {
        "id":            str(uuid.uuid4()),
        "project_id":    str(payload["project_id"]),
        "filename":      payload["filename"],
        "original_name": payload["original_name"],
        "file_path":     payload["file_path"],
        "file_size":     int(payload.get("file_size", 0)),
        "mime_type":     payload.get("mime_type", "application/octet-stream"),
        "width":         int(payload["width"]) if payload.get("width") else 0,
        "height":        int(payload["height"]) if payload.get("height") else 0,
        "duration":      float(payload["duration"]) if payload.get("duration") else 0.0,
        "status":        "pending",
        "created_at":    now,
    }
    rows = _read_parquet(_assets_path())
    rows.append(asset)
    _write_parquet(_assets_path(), rows, _ASSET_SCHEMA)
    return asset


def update_asset_status(asset_id: str, status: str) -> None:
    """
    Update the ``status`` field of an asset in-place.

    Valid status values
    -------------------
    - ``"pending"``   — not yet annotated.
    - ``"annotated"`` — at least one annotation exists.

    Called by
    ---------
    - ``annotations.create_annotation()`` → sets ``"annotated"``.
    - ``annotations.delete_annotation()`` → reverts to ``"pending"`` if no annotations remain.
    - ``annotations.bulk_create_annotations()`` → sets based on result count.
    """
    rows = _read_parquet(_assets_path())
    for r in rows:
        if r["id"] == asset_id:
            r["status"] = status
            break
    _write_parquet(_assets_path(), rows, _ASSET_SCHEMA)


def delete_asset(asset_id: str) -> dict | None:
    """
    Remove an asset row from ``assets.parquet`` and return it.

    The physical media file on disk is **not** deleted here; that is handled
    by the endpoint (``assets.delete_asset()``) after calling this function.

    Called by
    ---------
    - ``assets.delete_asset()`` endpoint

    Returns
    -------
    dict | None
        The deleted asset row (so the caller can remove the file), or
        ``None`` if the asset was not found.
    """
    rows = _read_parquet(_assets_path())
    target = None
    new_rows = []
    for r in rows:
        if r["id"] == asset_id:
            target = r
        else:
            new_rows.append(r)
    if target is None:
        return None
    _write_parquet(_assets_path(), new_rows, _ASSET_SCHEMA)
    return target


def _delete_assets_for_project(project_id: str) -> None:
    """
    Remove all asset rows for *project_id* from ``assets.parquet``.

    Called by
    ---------
    - ``delete_project()`` as part of the project cascade-delete.
    """
    rows = _read_parquet(_assets_path())
    new_rows = [r for r in rows if r["project_id"] != project_id]
    _write_parquet(_assets_path(), new_rows, _ASSET_SCHEMA)


def count_assets(project_id: str) -> tuple[int, int]:
    """Returns (total, annotated) counts."""
    assets = [r for r in _read_parquet(_assets_path()) if r["project_id"] == project_id]
    annotated = sum(1 for a in assets if a["status"] == "annotated")
    return len(assets), annotated


# ══════════════════════════════════════════════════════════════════════════════
# Annotations  (Parquet per project/asset)
# ══════════════════════════════════════════════════════════════════════════════

def _ann_path(project_id: str, asset_id: str) -> Path:
    """
    Build the path to one asset's annotation Parquet file and ensure its parent exists.

    Path: ``<DATA_DIR>/annotations/<project_id>/<asset_id>.parquet``

    Called by
    ---------
    All annotation CRUD functions in this module.
    """
    d = _annotations_dir() / project_id
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{asset_id}.parquet"


def _ann_to_row(ann: dict, asset_id: str, now: str) -> dict:
    """
    Convert an incoming annotation dict to a flat Parquet-ready row.

    Field mapping
    -------------
    ann field          →  Parquet column
    ----------------------------------------
    ann["id"]          →  id  (or a new UUID if absent)
    asset_id (param)   →  asset_id
    ann["label"]       →  label  (label name string, e.g. "car")
    ann["tool"]        →  tool   (e.g. "bbox", "polygon")
    ann["data"]        →  data   (JSON-encoded string, e.g. '{"x1":10,...}')
    ann["confidence"]  →  confidence  (float, default 1.0)
    ann["is_ai_generated"] → is_ai_generated (bool, default False)
    ann["frame_index"] →  frame_index  (-1 means None/not applicable)
    now (param)        →  updated_at
    ann["created_at"] or now → created_at
    """
    return {
        "id":              ann.get("id") or str(uuid.uuid4()),
        "asset_id":        asset_id,
        "label":           str(ann.get("label") or ""),   # label name string from labels.json
        "tool":            ann.get("tool", "bounding_box"),
        "data":            json.dumps(ann.get("data", {}), separators=(",", ":")),
        "confidence":      float(ann.get("confidence", 1.0)),
        "is_ai_generated": bool(ann.get("is_ai_generated", False)),
        "frame_index":     int(ann["frame_index"]) if ann.get("frame_index") is not None else -1,
        "created_at":      ann.get("created_at") or now,
        "updated_at":      now,
    }


def _row_to_ann(row: dict) -> dict:
    """
    Convert a raw Parquet row back to an annotation dict for API responses.

    Undoes the transformations done by ``_ann_to_row``:
    - ``data`` string is JSON-decoded back to a dict.
    - ``frame_index == -1`` is converted back to ``None``.
    """
    return {
        "id":              row["id"],
        "asset_id":        row["asset_id"],
        "label":           row.get("label") or "",   # label name string
        "tool":            row["tool"],
        "data":            json.loads(row["data"]) if isinstance(row["data"], str) else row["data"],
        "confidence":      row["confidence"],
        "is_ai_generated": row["is_ai_generated"],
        "frame_index":     row["frame_index"] if row.get("frame_index", -1) != -1 else None,
        "created_at":      row["created_at"],
        "updated_at":      row["updated_at"],
    }


def list_annotations(project_id: str, asset_id: str) -> list[dict]:
    """
    Return all annotation rows for a specific asset.

    Reads ``<DATA_DIR>/annotations/<project_id>/<asset_id>.parquet``.
    Each raw Parquet row has its ``data`` column JSON-decoded by ``_row_to_ann()``.

    Called by
    ---------
    - ``annotations.list_annotations()`` endpoint
    - ``annotations.delete_annotation()`` (to check if any remain after deletion)

    Returns
    -------
    list[dict]
        Annotation dicts with ``data`` already parsed from JSON string.
    """
    rows = _read_parquet(_ann_path(project_id, asset_id))
    return [_row_to_ann(r) for r in rows]


def create_annotation(project_id: str, payload: dict) -> dict:
    """
    Append a single annotation row to the asset's Parquet file.

    Parameters
    ----------
    project_id : str
        Parent project UUID (used in path construction).
    payload : dict
        Raw annotation dict from the endpoint (see ``_ann_to_row`` for mapping).

    Called by
    ---------
    - ``annotations.create_annotation()`` endpoint

    Returns
    -------
    dict
        The saved annotation row with ``data`` already parsed from JSON.
    """
    asset_id = str(payload["asset_id"])
    now = _utcnow()
    row = _ann_to_row(payload, asset_id, now)
    path = _ann_path(project_id, asset_id)
    rows = _read_parquet(path)
    rows.append(row)
    _write_parquet(path, rows, _ANN_SCHEMA)
    return _row_to_ann(row)


def bulk_create_annotations(project_id: str, payloads: list[dict]) -> list[dict]:
    """Replace ALL annotations for an asset atomically."""
    if not payloads:
        return []
    asset_id = str(payloads[0]["asset_id"])
    now = _utcnow()
    rows = [_ann_to_row(p, asset_id, now) for p in payloads]
    _write_parquet(_ann_path(project_id, asset_id), rows, _ANN_SCHEMA)
    return [_row_to_ann(r) for r in rows]


def update_annotation(project_id: str, asset_id: str, ann_id: str, patch: dict) -> dict | None:
    """
    Apply a partial update to a single annotation.

    Parameters
    ----------
    project_id, asset_id : str
        Used to locate the Parquet file path.
    ann_id : str
        UUID of the annotation to update.
    patch : dict
        Fields to change (``None`` values are ignored).

    Called by
    ---------
    - ``annotations.update_annotation()`` endpoint

    Returns
    -------
    dict | None
        Updated annotation dict, or ``None`` if not found.
    """
    path = _ann_path(project_id, asset_id)
    rows = _read_parquet(path)
    now = _utcnow()
    updated = None
    for i, r in enumerate(rows):
        if r["id"] == ann_id:
            current = _row_to_ann(r)
            current.update({k: v for k, v in patch.items() if v is not None})
            new_row = _ann_to_row(current, asset_id, now)
            new_row["id"] = ann_id
            new_row["created_at"] = r["created_at"]
            rows[i] = new_row
            updated = new_row
            break
    if updated is None:
        return None
    _write_parquet(path, rows, _ANN_SCHEMA)
    return _row_to_ann(updated)


def delete_annotation(project_id: str, asset_id: str, ann_id: str) -> bool:
    """
    Remove a single annotation from the asset's Parquet file.

    Called by
    ---------
    - ``annotations.delete_annotation()`` endpoint

    Returns
    -------
    bool
        ``True`` if the annotation was found and removed, ``False`` if not found.
    """
    path = _ann_path(project_id, asset_id)
    rows = _read_parquet(path)
    new_rows = [r for r in rows if r["id"] != ann_id]
    if len(new_rows) == len(rows):
        return False
    _write_parquet(path, new_rows, _ANN_SCHEMA)
    return True


def count_annotations_for_project(project_id: str) -> int:
    """
    Count the total number of annotation rows across all assets in a project.

    Called by
    ---------
    - ``system.get_stats()`` endpoint to report ``total_annotations``.

    Returns
    -------
    int
        Sum of annotation rows across all ``.parquet`` / ``.json`` files
        under ``<DATA_DIR>/annotations/<project_id>/``.
    """
    ann_dir = _annotations_dir() / project_id
    if not ann_dir.exists():
        return 0
    total = 0
    for f in ann_dir.iterdir():
        if f.suffix in (".parquet", ".json"):
            total += len(_read_parquet(f))
    return total


def _delete_annotations_for_project(project_id: str) -> None:
    """
    Delete the entire annotation directory for a project.

    Called by
    ---------
    - ``delete_project()`` as part of the cascade-delete.

    Removes
    -------
    ``<DATA_DIR>/annotations/<project_id>/`` and all Parquet files within it.
    """
    ann_dir = _annotations_dir() / project_id
    if ann_dir.exists():
        shutil.rmtree(ann_dir)


# ══════════════════════════════════════════════════════════════════════════════
# Housekeeping
# ══════════════════════════════════════════════════════════════════════════════

def ensure_data_dirs() -> None:
    """Create all required data directories on startup."""
    _data_dir().mkdir(parents=True, exist_ok=True)
    _annotations_dir().mkdir(parents=True, exist_ok=True)
