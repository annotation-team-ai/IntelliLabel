"""
IntelliLabel Backend — App Package
====================================

Top-level package for the IntelliLabel FastAPI backend.
No database is used; all persistence is Parquet/JSON files on disk.

Sub-packages
------------
app.config      — Pydantic settings (DATA_DIR, UPLOAD_DIR, CORS, …) loaded from .env
app.main        — FastAPI application factory, CORS, router wiring, lifespan
app.api.v1      — REST API routers (projects, assets, annotations, system, workspace)
app.services    — Business-logic layer (store.py: all Parquet/JSON read-write)
app.tools       — Per-tool annotation validators and export helpers (bbox, polygon, …)
"""
