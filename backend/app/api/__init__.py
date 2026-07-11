"""
IntelliLabel Backend — API Package
====================================

Namespace package for all REST API versions.

Current versions
----------------
app.api.v1  — Version 1 of the REST API.
              All routes are mounted under the ``/api/v1`` prefix by ``main.py``.

How versioning works
--------------------
``main.py`` imports ``api_router`` from ``app.api.v1.router`` and calls
``app.include_router(api_router, prefix="/api/v1")``.  To add v2, create
``app/api/v2/`` with its own ``router.py`` and mount it the same way.
"""
