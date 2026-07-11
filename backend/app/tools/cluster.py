"""
Cluster Annotation Tool
========================

Tool ID  : ``"cluster"``
Shortcut : ``M``
Icon     : ·· (scatter points)

What is a Cluster?
------------------
A cluster annotation marks a **group of related points** within an image.
Instead of drawing a bounding shape, the user clicks (or hovers over) several
locations to indicate the presence and spatial distribution of an object class
that cannot be neatly enclosed by a rectangle or polygon.

Typical use cases
-----------------
- Crowd counting (each head is a point, the group is the cluster)
- Flock / swarm detection in wildlife imagery
- Particle / cell counting in microscopy images
- Sparse keypoint annotation (e.g. joint positions in a crowd)
- Mean-shift / centroid seeding for unsupervised clustering algorithms

Mouse interaction (frontend context)
--------------------------------------
1. User picks the **Cluster** tool (shortcut ``M``).
2. Each **click** appends a new point to the annotation.
3. A visual badge (dot or crosshair) is rendered at each point.
4. Hovering over a cluster shows the centroid highlighted.
5. On save, the full list is POSTed.

Data Format (the ``data`` field in an annotation row)
------------------------------------------------------
::

    {
        "points": [
            [x0, y0],   # click 0
            [x1, y1],   # click 1
            ...         # N points, N ≥ 1
        ],
        "radius": 2.0   # optional visual radius in % units (for rendering dots)
    }

All coordinates are **percentages** of the image dimensions (0.0 – 100.0).
``radius`` is also a percentage of the image width.

API Flow
--------
::

    Frontend  ──POST /api/v1/annotations/──►  annotations.py
                    body: {asset_id, label, tool:"cluster",
                           data:{"points":[[x,y],…], "radius":2.0}}
                                │
                                ▼
                    store.create_annotation()   ← services/store.py
                                │
                                ▼
                    <DATA_DIR>/annotations/<project_id>/<asset_id>.parquet

Exports
-------
- ``centroid()``         → ``(cx, cy)`` mean centre of all points
- ``to_pixel_points()``  → points converted to pixel coordinates
- ``to_dict()``          → round-trips back to raw ``data`` dict
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple


# ── Data class ────────────────────────────────────────────────────────────────

@dataclass
class ClusterData:
    """Validated geometry for a single cluster annotation.

    Attributes
    ----------
    points : list of (float, float)
        Individual click / sample points in percentage coordinates.
        Must have at least 1 point.
    radius : float
        Visual rendering radius in percentage units (default ``2.0``).
        Does NOT affect the annotation data semantically.
    """
    points: List[Tuple[float, float]]
    radius: float = 2.0

    @property
    def count(self) -> int:
        """Number of points (e.g. number of objects in the cluster)."""
        return len(self.points)

    @property
    def centroid(self) -> Tuple[float, float]:
        """Mean centre ``(cx, cy)`` of all cluster points in percentage coordinates.

        Used by the frontend to position the cluster label chip.
        """
        xs = [p[0] for p in self.points]
        ys = [p[1] for p in self.points]
        return sum(xs) / len(xs), sum(ys) / len(ys)

    @property
    def bounding_box(self) -> Tuple[float, float, float, float]:
        """Axis-aligned bounding box ``(x1, y1, x2, y2)`` around all points."""
        xs = [p[0] for p in self.points]
        ys = [p[1] for p in self.points]
        return min(xs), min(ys), max(xs), max(ys)

    def spread(self) -> float:
        """Average distance from each point to the centroid.

        A spread near 0 means all points are stacked on top of each other.
        A high spread means points are thinly distributed across the image.
        """
        cx, cy = self.centroid
        return sum(math.hypot(x - cx, y - cy) for x, y in self.points) / self.count


# ── Tool handler ──────────────────────────────────────────────────────────────

class ClusterTool:
    """Handler for cluster (scatter-point group) annotation operations.

    All methods are static — use as ``ClusterTool.validate(data)``.

    Called by
    ---------
    - ``app.tools.get_tool("cluster")`` → returns this class
    - Future crowd-counting or density-map export pipelines.

    Mouse interaction
    -----------------
    Each mouse **click** adds one point.  Hovering over the cluster area
    shows a highlight ring around the centroid.  This is distinct from the
    contour tool which records ``mousemove`` events continuously.
    """

    TOOL_ID = "cluster"
    DISPLAY_NAME = "Cluster"
    SHORTCUT = "M"
    COLOR_HEX = "#e6dc35"
    MIN_POINTS = 1
    DEFAULT_RADIUS = 2.0  # percentage units

    # ── Validation ─────────────────────────────────────────────────────────

    @staticmethod
    def validate(data: Dict[str, Any]) -> ClusterData:
        """Validate and parse a raw ``data`` dict into a :class:`ClusterData`.

        Accepts both paired ``[[x,y],…]`` and flat ``[x0,y0,x1,y1,…]`` formats.

        Parameters
        ----------
        data : dict
            Raw annotation ``data`` field.

        Returns
        -------
        ClusterData
            Parsed, validated cluster.

        Raises
        ------
        ValueError
            If ``"points"`` is missing, empty, or any coordinate is out of range.

        Example
        -------
        ::

            ClusterTool.validate({
                "points": [[45, 50], [47, 52], [43, 48]],
                "radius": 2.0
            })
        """
        if "points" not in data:
            raise ValueError("Cluster data missing required field: 'points'")

        raw = data["points"]

        # Accept flat list [x0,y0,x1,y1,…] or paired [[x,y],…]
        if raw and isinstance(raw[0], (int, float)):
            if len(raw) % 2 != 0:
                raise ValueError("Flat cluster points list must have an even length")
            paired: List[Tuple[float, float]] = [
                (float(raw[i]), float(raw[i + 1])) for i in range(0, len(raw), 2)
            ]
        else:
            paired = [(float(p[0]), float(p[1])) for p in raw]

        if len(paired) < ClusterTool.MIN_POINTS:
            raise ValueError(
                f"Cluster requires at least {ClusterTool.MIN_POINTS} point, "
                f"got {len(paired)}"
            )

        for i, (x, y) in enumerate(paired):
            if not (0.0 <= x <= 100.0 and 0.0 <= y <= 100.0):
                raise ValueError(
                    f"Cluster point {i} ({x}, {y}) is out of range [0, 100]"
                )

        radius = float(data.get("radius", ClusterTool.DEFAULT_RADIUS))
        if radius < 0:
            raise ValueError(f"Cluster radius must be ≥ 0, got {radius}")

        return ClusterData(points=paired, radius=radius)

    # ── Geometry helpers ────────────────────────────────────────────────────

    @staticmethod
    def to_pixel_points(
        cluster: ClusterData, img_width: int, img_height: int
    ) -> List[Tuple[float, float]]:
        """Convert percentage-coordinate points to absolute pixel coordinates.

        Parameters
        ----------
        cluster : ClusterData
        img_width : int
        img_height : int

        Returns
        -------
        list of (float, float)
            ``[(x_px, y_px), …]``
        """
        return [
            (round(x / 100.0 * img_width, 2), round(y / 100.0 * img_height, 2))
            for x, y in cluster.points
        ]

    @staticmethod
    def to_density_map_seeds(cluster: ClusterData) -> List[Tuple[float, float]]:
        """Return cluster points as (x, y) seed coordinates for density-map models.

        Each point is a seed location that a Gaussian kernel density model
        (e.g. CSRNet, MCNN) can use to generate a crowd-density heatmap.

        Returns
        -------
        list of (float, float)
            Same as ``cluster.points`` — exposed here for semantic clarity in
            export pipelines.
        """
        return list(cluster.points)

    # ── Export ──────────────────────────────────────────────────────────────

    @staticmethod
    def to_dict(cluster: ClusterData) -> Dict[str, Any]:
        """Serialise a :class:`ClusterData` back to a plain ``data`` dict.

        Returns
        -------
        dict
            ``{"points": [[x,y],…], "radius": float}``
        """
        return {"points": list(cluster.points), "radius": cluster.radius}
