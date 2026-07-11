"""
IntelliLabel API — Version 1 Package
======================================

Sub-packages / modules
-----------------------
router.py       — Combines all endpoint routers into a single ``api_router``.
endpoints/      — One module per resource:
  projects.py   — CRUD for annotation projects + global label list.
  assets.py     — File upload, listing, and deletion of media assets.
  annotations.py— Create / read / update / delete individual annotations and
                   bulk-save all annotations for an asset atomically.
  system.py     — ``/health`` and ``/stats`` (aggregate counts from Parquet).
  workspace.py  — ``/workspace/demo`` — demo data for the annotation canvas.

Mounted at
----------
All routes in this package are prefixed ``/api/v1`` (set in ``main.py``).
Swagger UI is available at ``/api/docs``.
"""
