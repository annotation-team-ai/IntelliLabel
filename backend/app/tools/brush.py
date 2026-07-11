"""
Brush (Pixel-mask / Pencil Stroke) Annotation Tool
====================================================

Tool ID  : ``"brush"``
Shortcut : ``R``  (think: **R**aster mask)
Icon     : 🖌

What is a Brush annotation?
----------------------------
A brush annotation records the **path of a pencil / brush stroke** across an
image.  Unlike a polygon (which defines a closed shape boundary), a brush
stroke paints a thick swath of pixels, producing a **pixel-level segmentation
mask** directly.

The backend stores the *stroke geometry* (centre-line points + radius).
The frontend is responsible for **rasterising** this into a pixel mask for
display and export.

Typical use cases
-----------------
- Semantic segmentation mask painting (background erasing, hair/fur detail)
- Medical image annotation (tumour outline, organ boundary correction)
- Fine-grained instance segmentation where polygon edges are too coarse
- Sky / road / vegetation masking in aerial imagery
- Corrective annotation on top of SAM / automated masks

How the frontend creates a Brush annotation  (pencil-draw UX)
--------------------------------------------------------------
1. User picks the **Brush** tool (shortcut ``R``).
2. User adjusts the **brush radius** slider (5–50 px equivalent).
3. User holds the mouse button and **drags** across the image — like painting.
4. On every ``mousemove`` the current position is appended to ``points``.
5. On ``mouseup`` the stroke is finalised and POSTed to the API.

Mouse hover
-----------
- While hovering with the brush tool active, a **circle cursor** preview
  of radius ``brush_radius`` follows the mouse to show the paint area.
- This preview is rendered purely client-side; no API call is made.

Data Format (the ``data`` field in an annotation row)
------------------------------------------------------
::

    {
        "points": [
            [x0, y0],   # stroke sample 0
            [x1, y1],
            ...         # N points, N ≥ 2
        ],
        "brush_radius": 3.0,  # stroke half-width in % of image width
        "mode": "paint"       # "paint" | "erase"
    }

All coordinates are **percentages** of the image dimensions (0.0 – 100.0).
``brush_radius`` is a percentage so the stroke looks the same at any resolution.

``mode``
--------
- ``"paint"`` — adds pixels to the mask (default).
- ``"erase"`` — removes pixels from the mask (used to correct over-painting).

API Flow
--------
::

    Frontend  ──POST /api/v1/annotations/──►  annotations.py
                    body: {asset_id, label, tool:"brush",
                           data:{"points":[[x,y],…],
                                 "brush_radius":3.0, "mode":"paint"}}
                                │
                                ▼
                    store.create_annotation()   ← services/store.py
                                │
                                ▼
                    <DATA_DIR>/annotations/<project_id>/<asset_id>.parquet

Mask rasterisation
------------------
The Parquet file stores the *centre-line* geometry.  To produce a binary
mask PNG for training:

1. Load the ``points`` and ``brush_radius``.
2. Convert percentage coordinates to pixels.
3. Draw a filled circle of ``radius_px`` at each consecutive pair of points
   using ``cv2.circle`` or ``PIL.ImageDraw.ellipse``.
4. Optionally run ``cv2.polylines`` with thickness = ``2 * radius_px`` for a
   smoother result.

Exports
-------
- ``to_pixel_points()``  → stroke points in absolute pixel coordinates
- ``to_dict()``          → round-trips back to raw ``data`` dict
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, List, Tuple


# ── Data class ────────────────────────────────────────────────────────────────

@dataclass
class BrushData:
    """Validated geometry for a single brush-stroke annotation.

    Attributes
    ----------
    points : list of (float, float)
        Centre-line sample points of the stroke in percentage coordinates.
        Must have at least 2 points.
    brush_radius : float
        Half-width of the stroke in percentage of the image width.
        E.g. ``3.0`` means the stroke is 6% of the image width thick.
    mode : str
        ``"paint"`` adds pixels to the segmentation mask;
        ``"erase"`` removes pixels.  Default: ``"paint"``.
    """
    points: List[Tuple[float, float]]
    brush_radius: float = 3.0
    mode: str = "paint"

    @property
    def num_points(self) -> int:
        """Number of centre-line sample points."""
        return len(self.points)

    @property
    def stroke_length_pct(self) -> float:
        """Approximate length of the stroke centre-line in percentage units."""
        pts = self.points
        total = 0.0
        for i in range(len(pts) - 1):
            x0, y0 = pts[i]
            x1, y1 = pts[i + 1]
            total += math.hypot(x1 - x0, y1 - y0)
        return total

    @property
    def is_erase(self) -> bool:
        """``True`` if this stroke subtracts from the mask (eraser mode)."""
        return self.mode == "erase"

    @property
    def bounding_box(self) -> Tuple[float, float, float, float]:
        """Axis-aligned bounding box ``(x1, y1, x2, y2)`` expanded by brush radius."""
        xs = [p[0] for p in self.points]
        ys = [p[1] for p in self.points]
        r = self.brush_radius
        return (
            max(0.0, min(xs) - r),
            max(0.0, min(ys) - r),
            min(100.0, max(xs) + r),
            min(100.0, max(ys) + r),
        )


# ── Tool handler ──────────────────────────────────────────────────────────────

class BrushTool:
    """Handler for brush (pixel-mask pencil stroke) annotation operations.

    All methods are static — use as ``BrushTool.validate(data)``.

    Called by
    ---------
    - ``app.tools.get_tool("brush")`` → returns this class
    - Future mask-rasterisation export pipelines.

    Interaction model
    -----------------
    Hold mouse → drag → release.  On every ``mousemove`` the point is added
    to the stroke.  A circular cursor preview follows the mouse to show the
    painted area.  This is the closest tool to a traditional "pencil" in a
    graphics application.
    """

    TOOL_ID = "brush"
    DISPLAY_NAME = "Brush"
    SHORTCUT = "R"
    COLOR_HEX = "#ff6b6b"
    MIN_POINTS = 2
    MIN_RADIUS = 0.1   # percentage
    MAX_RADIUS = 20.0  # percentage (≈ very thick stroke)
    VALID_MODES = {"paint", "erase"}

    # ── Validation ─────────────────────────────────────────────────────────

    @staticmethod
    def validate(data: Dict[str, Any]) -> BrushData:
        """Validate and parse a raw ``data`` dict into a :class:`BrushData`.

        Accepts both paired ``[[x,y],…]`` and flat ``[x0,y0,x1,y1,…]`` formats
        for the ``points`` field.

        Parameters
        ----------
        data : dict
            Raw annotation ``data`` field.

        Returns
        -------
        BrushData
            Parsed, validated brush stroke.

        Raises
        ------
        ValueError
            If ``"points"`` is missing, has < 2 points, any coordinate is
            out of range, radius is invalid, or mode is unknown.

        Example
        -------
        ::

            BrushTool.validate({
                "points": [[10,20],[15,25],[20,30]],
                "brush_radius": 3.0,
                "mode": "paint"
            })
        """
        if "points" not in data:
            raise ValueError("Brush data missing required field: 'points'")

        raw = data["points"]

        # Accept flat list [x0,y0,…] or paired [[x,y],…]
        if raw and isinstance(raw[0], (int, float)):
            if len(raw) % 2 != 0:
                raise ValueError("Flat brush points list must have an even length")
            paired: List[Tuple[float, float]] = [
                (float(raw[i]), float(raw[i + 1])) for i in range(0, len(raw), 2)
            ]
        else:
            paired = [(float(p[0]), float(p[1])) for p in raw]

        if len(paired) < BrushTool.MIN_POINTS:
            raise ValueError(
                f"Brush stroke requires at least {BrushTool.MIN_POINTS} points, "
                f"got {len(paired)}"
            )

        for i, (x, y) in enumerate(paired):
            if not (0.0 <= x <= 100.0 and 0.0 <= y <= 100.0):
                raise ValueError(
                    f"Brush point {i} ({x}, {y}) is out of range [0, 100]"
                )

        radius = float(data.get("brush_radius", 3.0))
        if not (BrushTool.MIN_RADIUS <= radius <= BrushTool.MAX_RADIUS):
            raise ValueError(
                f"brush_radius must be between {BrushTool.MIN_RADIUS} and "
                f"{BrushTool.MAX_RADIUS}, got {radius}"
            )

        mode = str(data.get("mode", "paint"))
        if mode not in BrushTool.VALID_MODES:
            raise ValueError(
                f"Brush mode must be one of {BrushTool.VALID_MODES}, got '{mode}'"
            )

        return BrushData(points=paired, brush_radius=radius, mode=mode)

    # ── Geometry helpers ────────────────────────────────────────────────────

    @staticmethod
    def to_pixel_points(
        stroke: BrushData, img_width: int, img_height: int
    ) -> Dict[str, Any]:
        """Convert stroke to pixel coordinates for mask rasterisation.

        Returns all information needed to draw the mask with ``cv2`` or ``PIL``.

        Parameters
        ----------
        stroke : BrushData
        img_width : int
        img_height : int

        Returns
        -------
        dict
            ::

                {
                    "points": [(x_px, y_px), ...],
                    "radius_px": float,   # circle radius in pixels
                    "mode": "paint" | "erase"
                }

        Usage example (cv2)
        --------------------
        ::

            info = BrushTool.to_pixel_points(stroke, 640, 480)
            for x, y in info["points"]:
                cv2.circle(mask, (int(x), int(y)), int(info["radius_px"]),
                           255, thickness=-1)
        """
        pixel_pts = [
            (round(x / 100.0 * img_width, 2), round(y / 100.0 * img_height, 2))
            for x, y in stroke.points
        ]
        # radius is % of width by convention
        radius_px = round(stroke.brush_radius / 100.0 * img_width, 2)
        return {
            "points": pixel_pts,
            "radius_px": radius_px,
            "mode": stroke.mode,
        }

    # ── Export ──────────────────────────────────────────────────────────────

    @staticmethod
    def to_dict(stroke: BrushData) -> Dict[str, Any]:
        """Serialise a :class:`BrushData` back to a plain ``data`` dict.

        Returns
        -------
        dict
            ``{"points": [[x,y],…], "brush_radius": float, "mode": str}``
        """
        return {
            "points": list(stroke.points),
            "brush_radius": stroke.brush_radius,
            "mode": stroke.mode,
        }
