"""
BBox (Bounding Box) Annotation Tool
=====================================

Tool ID  : ``"bbox"``
Shortcut : ``B``
Icon     : □

What is a Bounding Box?
-----------------------
A bounding box (BBox) is an axis-aligned rectangle that tightly wraps an
object of interest in an image or video frame.  It is the **most common**
annotation type for object detection tasks.

Data Format (the ``data`` field in an annotation row)
-----------------------------------------------------
The ``data`` JSON object stored in Parquet has the following shape::

    {
        "x1": float,   # left edge   (0 – 100, percentage of image width)
        "y1": float,   # top edge    (0 – 100, percentage of image height)
        "x2": float,   # right edge  (0 – 100)
        "y2": float    # bottom edge (0 – 100)
    }

All coordinates are **percentages** of the image dimensions so that
annotations remain valid regardless of the rendered display size.

How the frontend creates a BBox
--------------------------------
1. User picks the **BBox** tool (shortcut B) in ``App.tsx``.
2. User clicks + drags on the image canvas (``image-stage`` div).
3. ``handleStageMouseDown`` / ``handleStageMouseMove`` / ``handleStageMouseUp``
   record the drag from ``drawStart`` → ``drawCurrent``.
4. On mouse-up, ``App.tsx`` builds an ``Annotation`` object::

       {
           id: crypto.randomUUID(),
           class_name: selectedLabel,    # from labels.json via /api/v1/projects/labels
           tool: "bbox",
           color: getLabelColor(selectedLabel),
           label_x: x1, label_y: y1,    # top-left for label chip position
           points: [x1,y1, x2,y1, x2,y2, x1,y2]  # rectangle as polygon points
       }

   The ``points`` array is rendered by the SVG ``<polygon>`` overlay.

API Flow
--------
::

    Frontend  ──POST /api/v1/annotations/──►  annotations.py (endpoint)
                    body: {asset_id, label, tool:"bbox", data:{x1,y1,x2,y2}}
                                │
                                ▼
                    store.create_annotation()   ← services/store.py
                                │
                                ▼
                    Written to <DATA_DIR>/annotations/<project_id>/<asset_id>.parquet

Exports
-------
- ``to_coco()``  → COCO-format ``[x, y, width, height]`` (absolute pixels, needs image dims)
- ``to_yolo()``  → YOLO-format ``[cx, cy, w, h]`` (all normalised 0–1)
- ``to_pascal_voc()`` → Pascal VOC ``<bndbox>`` dict
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Any, Dict, List


# ── Data class ────────────────────────────────────────────────────────────────

@dataclass
class BBoxData:
    """Validated geometry for a single bounding box annotation.

    All values are **percentages** (0.0 – 100.0) of the image dimensions.

    Attributes
    ----------
    x1 : float
        Left edge percentage.
    y1 : float
        Top edge percentage.
    x2 : float
        Right edge percentage (must be > x1).
    y2 : float
        Bottom edge percentage (must be > y1).
    """
    x1: float
    y1: float
    x2: float
    y2: float

    @property
    def width_pct(self) -> float:
        """Width as percentage of image width."""
        return self.x2 - self.x1

    @property
    def height_pct(self) -> float:
        """Height as percentage of image height."""
        return self.y2 - self.y1

    @property
    def area_pct(self) -> float:
        """Approximate area in percentage-squared units."""
        return self.width_pct * self.height_pct

    @property
    def center(self) -> tuple[float, float]:
        """(cx, cy) centre of the box in percentage coordinates."""
        return ((self.x1 + self.x2) / 2, (self.y1 + self.y2) / 2)


# ── Tool handler ──────────────────────────────────────────────────────────────

class BBoxTool:
    """Handler for all bounding-box annotation operations.

    This class is **never instantiated** — all methods are ``@staticmethod``
    or ``@classmethod`` so callers can do ``BBoxTool.validate(data)`` directly.

    Called by
    ---------
    - ``app.tools.get_tool("bbox")`` → returns this class
    - Future export pipelines, validation middleware, etc.
    """

    TOOL_ID = "bbox"
    DISPLAY_NAME = "Bounding Box"
    SHORTCUT = "B"
    COLOR_HEX = "#31d463"
    MIN_SIZE_PCT = 0.1  # ignore boxes smaller than 0.1% (accidental clicks)

    # ── Validation ─────────────────────────────────────────────────────────

    @staticmethod
    def validate(data: Dict[str, Any]) -> BBoxData:
        """Validate and parse a raw ``data`` dict into a :class:`BBoxData`.

        Parameters
        ----------
        data : dict
            Raw annotation ``data`` field, e.g. ``{"x1":10,"y1":20,"x2":50,"y2":80}``.

        Returns
        -------
        BBoxData
            Parsed, validated bounding box.

        Raises
        ------
        ValueError
            If any coordinate is missing, out of range, or if the box is
            degenerate (x2 ≤ x1 or y2 ≤ y1).

        Example
        -------
        ::

            BBoxTool.validate({"x1": 10, "y1": 20, "x2": 50, "y2": 80})
            # → BBoxData(x1=10.0, y1=20.0, x2=50.0, y2=80.0)
        """
        required = ("x1", "y1", "x2", "y2")
        for key in required:
            if key not in data:
                raise ValueError(f"BBox data missing required field: '{key}'")

        x1, y1, x2, y2 = (float(data[k]) for k in required)

        for name, val in (("x1", x1), ("y1", y1), ("x2", x2), ("y2", y2)):
            if not (0.0 <= val <= 100.0):
                raise ValueError(f"BBox '{name}' must be 0–100, got {val}")

        if x2 <= x1:
            raise ValueError(f"BBox x2 ({x2}) must be greater than x1 ({x1})")
        if y2 <= y1:
            raise ValueError(f"BBox y2 ({y2}) must be greater than y1 ({y1})")

        bbox = BBoxData(x1=x1, y1=y1, x2=x2, y2=y2)

        if bbox.width_pct < BBoxTool.MIN_SIZE_PCT or bbox.height_pct < BBoxTool.MIN_SIZE_PCT:
            raise ValueError(
                f"BBox too small ({bbox.width_pct:.2f}×{bbox.height_pct:.2f}%). "
                f"Minimum size is {BBoxTool.MIN_SIZE_PCT}%."
            )

        return bbox

    # ── Geometry helpers ────────────────────────────────────────────────────

    @staticmethod
    def from_points(points: List[float]) -> BBoxData:
        """Build a :class:`BBoxData` from an 8-value ``points`` list.

        The frontend stores a BBox as 4 polygon corners:
        ``[x1,y1, x2,y1, x2,y2, x1,y2]`` (top-left → top-right → …).

        Parameters
        ----------
        points : list of float
            Flat list of 8 floats: ``[x1, y1, x2, y1, x2, y2, x1, y2]``.

        Returns
        -------
        BBoxData

        Raises
        ------
        ValueError
            If *points* does not contain exactly 8 values.

        Example
        -------
        ::

            BBoxTool.from_points([10, 20, 50, 20, 50, 80, 10, 80])
            # → BBoxData(x1=10, y1=20, x2=50, y2=80)
        """
        if len(points) != 8:
            raise ValueError(f"BBox points must have 8 values, got {len(points)}")
        xs = [points[i] for i in (0, 2, 4, 6)]
        ys = [points[i] for i in (1, 3, 5, 7)]
        return BBoxData(x1=min(xs), y1=min(ys), x2=max(xs), y2=max(ys))

    @staticmethod
    def to_points(bbox: BBoxData) -> List[float]:
        """Convert a :class:`BBoxData` to the 8-value polygon points list.

        Output: ``[x1,y1, x2,y1, x2,y2, x1,y2]``

        Called by
        ---------
        - Frontend-sync helpers when converting stored data back to SVG polygon format.
        """
        return [
            bbox.x1, bbox.y1,
            bbox.x2, bbox.y1,
            bbox.x2, bbox.y2,
            bbox.x1, bbox.y2,
        ]

    # ── Export helpers ──────────────────────────────────────────────────────

    @staticmethod
    def to_coco(bbox: BBoxData, img_width: int, img_height: int) -> List[float]:
        """Convert to COCO annotation format: ``[x, y, width, height]`` (pixels).

        Parameters
        ----------
        bbox : BBoxData
            Validated bounding box in percentage coordinates.
        img_width : int
            Actual image width in pixels.
        img_height : int
            Actual image height in pixels.

        Returns
        -------
        list of float
            ``[x_min_px, y_min_px, width_px, height_px]``

        Example
        -------
        ::

            BBoxTool.to_coco(bbox, img_width=640, img_height=480)
            # → [64.0, 96.0, 256.0, 288.0]
        """
        x = bbox.x1 / 100.0 * img_width
        y = bbox.y1 / 100.0 * img_height
        w = bbox.width_pct / 100.0 * img_width
        h = bbox.height_pct / 100.0 * img_height
        return [round(x, 2), round(y, 2), round(w, 2), round(h, 2)]

    @staticmethod
    def to_yolo(bbox: BBoxData) -> List[float]:
        """Convert to YOLO format: ``[cx, cy, w, h]`` all normalised 0–1.

        Parameters
        ----------
        bbox : BBoxData
            Validated bounding box in percentage coordinates.

        Returns
        -------
        list of float
            ``[center_x, center_y, width, height]`` each in range 0–1.

        Example
        -------
        ::

            BBoxTool.to_yolo(BBoxData(10, 20, 50, 80))
            # → [0.3, 0.5, 0.4, 0.6]
        """
        cx, cy = bbox.center
        return [
            round(cx / 100.0, 6),
            round(cy / 100.0, 6),
            round(bbox.width_pct / 100.0, 6),
            round(bbox.height_pct / 100.0, 6),
        ]

    @staticmethod
    def to_pascal_voc(bbox: BBoxData, img_width: int, img_height: int) -> Dict[str, int]:
        """Convert to Pascal VOC ``<bndbox>`` format (pixel integers).

        Returns
        -------
        dict
            ``{"xmin": int, "ymin": int, "xmax": int, "ymax": int}``
        """
        return {
            "xmin": int(bbox.x1 / 100.0 * img_width),
            "ymin": int(bbox.y1 / 100.0 * img_height),
            "xmax": int(bbox.x2 / 100.0 * img_width),
            "ymax": int(bbox.y2 / 100.0 * img_height),
        }

    @staticmethod
    def to_dict(bbox: BBoxData) -> Dict[str, float]:
        """Serialize a :class:`BBoxData` back to a plain ``data`` dict for storage.

        Returns
        -------
        dict
            ``{"x1": float, "y1": float, "x2": float, "y2": float}``
        """
        return asdict(bbox)
