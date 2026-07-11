"""
Contour (Free-hand / Open-path) Annotation Tool
=================================================

Tool ID  : ``"contour"``
Shortcut : ``C``
Icon     : ∿

What is a Contour?
------------------
A contour is an **open** polyline drawn by tracing object boundaries (or any
path) with the mouse held down (pencil / freehand mode).  Unlike a polygon, a
contour does NOT have to close back on its first point.

Typical use cases
-----------------
- Lane-line annotation in autonomous driving
- Road edge / kerb tracing
- Object boundary sketching before closure
- Medical radiology: nerve / vessel paths
- Free-hand text-block highlighting

How the frontend creates a Contour
------------------------------------
1. User picks the **Contour** tool (shortcut ``C``).
2. User presses the mouse button and **drags** across the image — each
   ``mousemove`` event appends the current (x, y) position to a running list.
3. On ``mouseup``, the frontend POSTs the accumulated point list.

Mouse-hover preview
-------------------
While dragging, the frontend renders a live SVG ``<polyline>`` by continuously
appending to the ``points`` array in component state.  This is a pure
front-end operation; the backend only receives the final list.

Data Format (the ``data`` field in an annotation row)
------------------------------------------------------
::

    {
        "points": [
            [x0, y0],   # first sampled point
            [x1, y1],
            ...         # N points, N ≥ 2
        ],
        "closed": false  # always false for contour (true → use PolygonTool)
    }

All coordinates are **percentages** of the image dimensions (0.0 – 100.0).

API Flow
--------
::

    Frontend  ──POST /api/v1/annotations/──►  annotations.py
                    body: {asset_id, label, tool:"contour",
                           data:{"points":[[x,y],…], "closed":false}}
                                │
                                ▼
                    store.create_annotation()   ← services/store.py
                                │
                                ▼
                    <DATA_DIR>/annotations/<project_id>/<asset_id>.parquet

Exports
-------
- ``to_svg_polyline()``  → SVG ``<polyline points="…">`` attribute string
- ``to_flat()``          → flat ``[x0,y0,x1,y1,…]`` list
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, List, Tuple


# ── Data class ────────────────────────────────────────────────────────────────

@dataclass
class ContourData:
    """Validated geometry for a single contour (open polyline) annotation.

    Attributes
    ----------
    points : list of (float, float)
        Ordered sample points in percentage coordinates.  Must have ≥ 2 points.
    closed : bool
        Always ``False`` for a contour.  Set to ``True`` to get a polygon instead.
    """
    points: List[Tuple[float, float]]
    closed: bool = False

    @property
    def num_points(self) -> int:
        """Number of sampled points in the contour."""
        return len(self.points)

    @property
    def length_pct(self) -> float:
        """Approximate arc-length of the contour in percentage units.

        Computed as the sum of Euclidean distances between consecutive
        sample points.  This is an *under-estimate* of the true curve length
        because the samples are discrete.
        """
        pts = self.points
        total = 0.0
        for i in range(len(pts) - 1):
            x0, y0 = pts[i]
            x1, y1 = pts[i + 1]
            total += math.hypot(x1 - x0, y1 - y0)
        return total

    @property
    def bounding_box(self) -> Tuple[float, float, float, float]:
        """Axis-aligned bounding box ``(x1, y1, x2, y2)`` of the contour."""
        xs = [p[0] for p in self.points]
        ys = [p[1] for p in self.points]
        return min(xs), min(ys), max(xs), max(ys)


# ── Tool handler ──────────────────────────────────────────────────────────────

class ContourTool:
    """Handler for all contour (free-hand open polyline) annotation operations.

    All methods are static — use as ``ContourTool.validate(data)``.

    Called by
    ---------
    - ``app.tools.get_tool("contour")`` → returns this class
    - Future export pipelines, length-computation services, etc.

    Mouse interaction (frontend context)
    -------------------------------------
    The tool records points on every ``mousemove`` while the button is pressed.
    On ``mouseup`` the final list is POSTed.  This gives a "pencil drawing"
    feel with real-time preview.
    """

    TOOL_ID = "contour"
    DISPLAY_NAME = "Contour"
    SHORTCUT = "C"
    COLOR_HEX = "#ef8b35"
    MIN_POINTS = 2

    # ── Validation ─────────────────────────────────────────────────────────

    @staticmethod
    def validate(data: Dict[str, Any]) -> ContourData:
        """Validate and parse a raw ``data`` dict into a :class:`ContourData`.

        Accepts both paired ``[[x,y],…]`` and flat ``[x0,y0,x1,y1,…]`` formats.

        Parameters
        ----------
        data : dict
            Raw annotation ``data`` field.

        Returns
        -------
        ContourData
            Parsed, validated contour.

        Raises
        ------
        ValueError
            If ``"points"`` is missing, has fewer than 2 points, or any
            coordinate is out of the 0–100 range.

        Example
        -------
        ::

            ContourTool.validate({
                "points": [[10,20],[30,40],[50,30]],
                "closed": False
            })
        """
        if "points" not in data:
            raise ValueError("Contour data missing required field: 'points'")

        raw = data["points"]

        # Accept flat list [x0,y0,x1,y1,…] or paired [[x,y],…]
        if raw and isinstance(raw[0], (int, float)):
            if len(raw) % 2 != 0:
                raise ValueError("Flat contour points list must have an even length")
            paired: List[Tuple[float, float]] = [
                (float(raw[i]), float(raw[i + 1])) for i in range(0, len(raw), 2)
            ]
        else:
            paired = [(float(p[0]), float(p[1])) for p in raw]

        if len(paired) < ContourTool.MIN_POINTS:
            raise ValueError(
                f"Contour requires at least {ContourTool.MIN_POINTS} points, "
                f"got {len(paired)}"
            )

        for i, (x, y) in enumerate(paired):
            if not (0.0 <= x <= 100.0 and 0.0 <= y <= 100.0):
                raise ValueError(
                    f"Contour point {i} ({x}, {y}) is out of range [0, 100]"
                )

        return ContourData(
            points=paired,
            closed=bool(data.get("closed", False)),
        )

    # ── Geometry helpers ────────────────────────────────────────────────────

    @staticmethod
    def to_flat(contour: ContourData) -> List[float]:
        """Convert a :class:`ContourData` to a flat ``[x0,y0,x1,y1,…]`` list.

        Returns
        -------
        list of float
        """
        result: List[float] = []
        for x, y in contour.points:
            result.extend([x, y])
        return result

    @staticmethod
    def to_svg_polyline(contour: ContourData) -> str:
        """Return the SVG ``points`` attribute string for a ``<polyline>`` element.

        Format: ``"x0,y0 x1,y1 x2,y2 …"``

        Called by
        ---------
        - Frontend SVG layer when rendering the mouse-hover preview and the
          saved contour overlay.

        Example
        -------
        ::

            ContourTool.to_svg_polyline(contour)
            # → "10,20 30,40 50,30"
        """
        return " ".join(f"{x},{y}" for x, y in contour.points)

    # ── Export helpers ──────────────────────────────────────────────────────

    @staticmethod
    def to_pixel_points(
        contour: ContourData, img_width: int, img_height: int
    ) -> List[Tuple[float, float]]:
        """Convert percentage-coordinate points to absolute pixel coordinates.

        Parameters
        ----------
        contour : ContourData
        img_width : int
            Image width in pixels.
        img_height : int
            Image height in pixels.

        Returns
        -------
        list of (float, float)
            ``[(x_px, y_px), …]``

        Example
        -------
        ::

            ContourTool.to_pixel_points(contour, 640, 480)
            # → [(64.0, 96.0), (192.0, 192.0), ...]
        """
        return [
            (round(x / 100.0 * img_width, 2), round(y / 100.0 * img_height, 2))
            for x, y in contour.points
        ]

    @staticmethod
    def to_dict(contour: ContourData) -> Dict[str, Any]:
        """Serialise a :class:`ContourData` back to a plain ``data`` dict.

        Returns
        -------
        dict
            ``{"points": [[x,y],…], "closed": bool}``
        """
        return {"points": list(contour.points), "closed": contour.closed}
