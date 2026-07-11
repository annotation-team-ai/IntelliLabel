"""
Polygon Annotation Tool
========================

Tool ID  : ``"polygon"``
Shortcut : ``P``
Icon     : ⬟

What is a Polygon?
------------------
A polygon annotation is a closed, multi-vertex shape that traces the exact
boundary of an object.  Unlike a bounding box, a polygon can have any number
of vertices (≥ 3) and follows the object's silhouette much more precisely.

Typical use cases
-----------------
- Instance segmentation training data (COCO Segmentation, SAM, Mask R-CNN)
- Building footprints in aerial imagery
- Lane boundaries in autonomous driving

Data Format (the ``data`` field in an annotation row)
-----------------------------------------------------
::

    {
        "points": [
            [x0, y0],   # vertex 0
            [x1, y1],   # vertex 1
            ...         # N vertices total, N ≥ 3
        ],
        "closed": true  # always true for polygon (false → contour)
    }

All coordinates are **percentages** of the image dimensions (0.0 – 100.0).

How the frontend creates a Polygon
-----------------------------------
Currently the frontend stores polygon ``points`` as a **flat list**
``[x0,y0, x1,y1, …]`` under the ``Annotation.points`` field and renders
them via the SVG ``<polygon>`` element.

When a "polygon" annotation is POSTed to the API, the ``data`` field should
contain the paired list form ``[[x0,y0],[x1,y1],…]``.

API Flow
--------
::

    Frontend  ──POST /api/v1/annotations/──►  annotations.py
                    body: {asset_id, label, tool:"polygon",
                           data:{"points":[[x,y],…], "closed":true}}
                                │
                                ▼
                    store.create_annotation()   ← services/store.py
                                │
                                ▼
                    <DATA_DIR>/annotations/<project_id>/<asset_id>.parquet

Exports
-------
- ``to_coco()``  → flat COCO segmentation list ``[x0,y0,x1,y1,…]`` (pixels)
- ``to_svg_points()`` → SVG ``points`` attribute string ``"x0,y0 x1,y1 …"``
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Tuple


# ── Data class ────────────────────────────────────────────────────────────────

@dataclass
class PolygonData:
    """Validated geometry for a single polygon annotation.

    Attributes
    ----------
    points : list of (float, float)
        Ordered vertex list in percentage coordinates.  Must have ≥ 3 vertices.
    closed : bool
        Always ``True`` for polygons (``False`` → use ContourTool instead).
    """
    points: List[Tuple[float, float]]
    closed: bool = True

    @property
    def num_vertices(self) -> int:
        """Number of vertices in the polygon."""
        return len(self.points)

    @property
    def perimeter_pct(self) -> float:
        """Approximate perimeter in percentage units."""
        pts = self.points
        total = 0.0
        for i in range(len(pts)):
            x0, y0 = pts[i]
            x1, y1 = pts[(i + 1) % len(pts)]
            total += math.hypot(x1 - x0, y1 - y0)
        return total

    @property
    def area_pct(self) -> float:
        """Signed area using the shoelace formula (percentage-squared units)."""
        pts = self.points
        n = len(pts)
        total = 0.0
        for i in range(n):
            x0, y0 = pts[i]
            x1, y1 = pts[(i + 1) % n]
            total += (x0 * y1) - (x1 * y0)
        return abs(total) / 2.0

    @property
    def centroid(self) -> Tuple[float, float]:
        """Centroid (cx, cy) of the polygon in percentage coordinates."""
        xs = [p[0] for p in self.points]
        ys = [p[1] for p in self.points]
        return sum(xs) / len(xs), sum(ys) / len(ys)

    @property
    def bounding_box(self) -> Tuple[float, float, float, float]:
        """Axis-aligned bounding box ``(x1, y1, x2, y2)`` of the polygon."""
        xs = [p[0] for p in self.points]
        ys = [p[1] for p in self.points]
        return min(xs), min(ys), max(xs), max(ys)


# ── Tool handler ──────────────────────────────────────────────────────────────

class PolygonTool:
    """Handler for all polygon annotation operations.

    All methods are static — use as ``PolygonTool.validate(data)``.

    Called by
    ---------
    - ``app.tools.get_tool("polygon")`` → returns this class
    - Future export pipelines, area-computation services, etc.
    """

    TOOL_ID = "polygon"
    DISPLAY_NAME = "Polygon"
    SHORTCUT = "P"
    COLOR_HEX = "#2e9eea"
    MIN_VERTICES = 3

    # ── Validation ─────────────────────────────────────────────────────────

    @staticmethod
    def validate(data: Dict[str, Any]) -> PolygonData:
        """Validate and parse a raw ``data`` dict into a :class:`PolygonData`.

        Accepts both paired ``[[x,y],…]`` and flat ``[x0,y0,x1,y1,…]`` formats.

        Parameters
        ----------
        data : dict
            Raw annotation ``data`` field.

        Returns
        -------
        PolygonData
            Parsed, validated polygon.

        Raises
        ------
        ValueError
            If ``"points"`` is missing, has fewer than 3 vertices, or any
            coordinate is out of the 0–100 range.

        Example
        -------
        ::

            PolygonTool.validate({
                "points": [[10,20],[50,10],[80,60],[40,70]],
                "closed": True
            })
        """
        if "points" not in data:
            raise ValueError("Polygon data missing required field: 'points'")

        raw = data["points"]

        # Accept flat list [x0,y0,x1,y1,…] or paired [[x,y],…]
        if raw and isinstance(raw[0], (int, float)):
            if len(raw) % 2 != 0:
                raise ValueError("Flat polygon points list must have an even length")
            paired: List[Tuple[float, float]] = [
                (float(raw[i]), float(raw[i + 1])) for i in range(0, len(raw), 2)
            ]
        else:
            paired = [(float(p[0]), float(p[1])) for p in raw]

        if len(paired) < PolygonTool.MIN_VERTICES:
            raise ValueError(
                f"Polygon requires at least {PolygonTool.MIN_VERTICES} vertices, "
                f"got {len(paired)}"
            )

        for i, (x, y) in enumerate(paired):
            if not (0.0 <= x <= 100.0 and 0.0 <= y <= 100.0):
                raise ValueError(
                    f"Polygon vertex {i} ({x}, {y}) is out of range [0, 100]"
                )

        return PolygonData(points=paired, closed=bool(data.get("closed", True)))

    # ── Geometry helpers ────────────────────────────────────────────────────

    @staticmethod
    def from_flat(flat: List[float]) -> PolygonData:
        """Build a :class:`PolygonData` from the flat ``[x0,y0,…]`` format.

        Used when converting frontend ``Annotation.points`` into the canonical
        data model.

        Parameters
        ----------
        flat : list of float
            Flat list of coordinate values.

        Returns
        -------
        PolygonData

        Example
        -------
        ::

            PolygonTool.from_flat([10,20, 50,10, 80,60])
            # → PolygonData(points=[(10,20),(50,10),(80,60)], closed=True)
        """
        return PolygonTool.validate({"points": flat, "closed": True})

    @staticmethod
    def to_flat(poly: PolygonData) -> List[float]:
        """Convert a :class:`PolygonData` to a flat ``[x0,y0,x1,y1,…]`` list.

        Returns
        -------
        list of float
        """
        result: List[float] = []
        for x, y in poly.points:
            result.extend([x, y])
        return result

    @staticmethod
    def to_svg_points(poly: PolygonData) -> str:
        """Return the SVG ``points`` attribute string ``"x0,y0 x1,y1 …"``.

        Example
        -------
        ::

            PolygonTool.to_svg_points(poly)
            # → "10,20 50,10 80,60"
        """
        return " ".join(f"{x},{y}" for x, y in poly.points)

    # ── Export helpers ──────────────────────────────────────────────────────

    @staticmethod
    def to_coco(poly: PolygonData, img_width: int, img_height: int) -> List[float]:
        """Convert to COCO segmentation format: flat pixel list ``[x0,y0,…]``.

        Parameters
        ----------
        poly : PolygonData
        img_width : int
            Image width in pixels.
        img_height : int
            Image height in pixels.

        Returns
        -------
        list of float
            Flat ``[x0_px, y0_px, x1_px, y1_px, …]`` in pixel coordinates.

        Example
        -------
        ::

            PolygonTool.to_coco(poly, 640, 480)
            # → [64.0, 96.0, 320.0, 48.0, ...]
        """
        result: List[float] = []
        for x_pct, y_pct in poly.points:
            result.append(round(x_pct / 100.0 * img_width, 2))
            result.append(round(y_pct / 100.0 * img_height, 2))
        return result

    @staticmethod
    def to_dict(poly: PolygonData) -> Dict[str, Any]:
        """Serialise a :class:`PolygonData` back to a plain ``data`` dict.

        Returns
        -------
        dict
            ``{"points": [[x,y],…], "closed": bool}``
        """
        return {"points": list(poly.points), "closed": poly.closed}
