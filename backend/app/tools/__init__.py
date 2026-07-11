"""
IntelliLabel — Annotation Tools Package
========================================

This package contains one module per labeling tool type supported by IntelliLabel.
Each module is completely self-contained: it defines the data schema, validation
rules, geometry helpers, and export utilities for that specific tool.

Supported Tools
---------------
+------------+----------+---------------------------------------------------+
| Module     | Shortcut | Description                                       |
+============+==========+===================================================+
| bbox       | B        | Axis-aligned Bounding Box (rectangle)             |
| polygon    | P        | Closed polygon with any number of vertices        |
| contour    | C        | Free-hand / open contour line                     |
| cluster    | M        | Group of scattered points (mean-shift cluster)    |
| text       | T        | Transcription annotation attached to a region     |
| brush      | R        | Pixel-mask (brush stroke) segmentation            |
+------------+----------+---------------------------------------------------+

How tools are used
------------------
1. The **frontend** (App.tsx) lets the user pick a tool from the Tool Palette.
2. When the user finishes drawing, the frontend POSTs to::

       POST /api/v1/annotations/
       POST /api/v1/annotations/bulk

   The JSON body's ``"tool"`` field must match one of the keys below.
3. The **store** (services/store.py) persists the raw annotation dict to
   ``<DATA_DIR>/annotations/<project_id>/<asset_id>.parquet``.
4. This package is used by any future service-layer code that needs to
   *validate*, *transform*, or *export* annotations in a tool-aware way.

Usage example
-------------
::

    from app.tools import get_tool, TOOL_REGISTRY

    handler = get_tool("bbox")          # → app.tools.bbox.BBoxTool
    validated = handler.validate(data)  # raises ValueError on bad data
    coco = handler.to_coco(validated)   # converts to COCO format dict

"""

from __future__ import annotations

from typing import Dict, Type

from app.tools.bbox import BBoxTool
from app.tools.polygon import PolygonTool
from app.tools.contour import ContourTool
from app.tools.cluster import ClusterTool
from app.tools.text import TextTool
from app.tools.brush import BrushTool


# ── Central registry ──────────────────────────────────────────────────────────
# Maps the ``tool`` field stored in the annotation parquet row to its handler.
# Every annotation written by the frontend or the API must use one of these keys.

TOOL_REGISTRY: Dict[str, type] = {
    "bbox":     BBoxTool,
    "polygon":  PolygonTool,
    "contour":  ContourTool,
    "cluster":  ClusterTool,
    "text":     TextTool,
    "brush":    BrushTool,
}

VALID_TOOL_IDS = list(TOOL_REGISTRY.keys())


def get_tool(tool_id: str) -> type:
    """Return the tool handler class for *tool_id*.

    Called by
    ---------
    - Any service-layer code that needs tool-specific validation/export logic.

    Parameters
    ----------
    tool_id:
        One of ``"bbox"``, ``"polygon"``, ``"contour"``,
        ``"cluster"``, ``"text"``, ``"brush"``.

    Returns
    -------
    type
        The tool handler *class* (not an instance).

    Raises
    ------
    ValueError
        If *tool_id* is not in the registry.

    Example
    -------
    ::

        handler = get_tool("polygon")
        handler.validate({"points": [[10,20],[30,40],[50,60]]})
    """
    try:
        return TOOL_REGISTRY[tool_id]
    except KeyError:
        raise ValueError(
            f"Unknown tool '{tool_id}'. "
            f"Valid tools: {', '.join(VALID_TOOL_IDS)}"
        )


__all__ = [
    "TOOL_REGISTRY",
    "VALID_TOOL_IDS",
    "get_tool",
    "BBoxTool",
    "PolygonTool",
    "ContourTool",
    "ClusterTool",
    "TextTool",
    "BrushTool",
]
