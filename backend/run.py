"""
IntelliLabel Backend — Uvicorn Entry Point
==========================================

Usage
-----
Run directly (development):
    python run.py

Or via uvicorn CLI:
    uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

Docker
------
The Dockerfile also calls this file via `CMD ["python", "run.py"]`.
The host must be ``0.0.0.0`` so that Docker's port-forwarding works.

What happens at startup
-----------------------
1. Uvicorn loads ``app.main:app`` (FastAPI application in ``backend/app/main.py``).
2. The FastAPI ``lifespan`` context manager runs:
   a. ``ensure_data_dirs()`` → creates ``<DATA_DIR>/annotations/`` if absent.
   b. ``os.makedirs(UPLOAD_DIR, ...)`` → creates the uploads folder.
3. The API is now ready to serve requests on port 8000.
"""
import uvicorn

if __name__ == "__main__":
    # Must bind to 0.0.0.0 inside Docker to expose ports to the host machine
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)