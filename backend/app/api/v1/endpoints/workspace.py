"""Annotation workspace endpoints.

The demo workspace gives the desktop shell enough structured data to render an
annotation experience before a user has uploaded project media.
"""
from fastapi import APIRouter

router = APIRouter(prefix="/workspace", tags=["Workspace"])


@router.get("/demo")
def get_demo_workspace():
    """Return a ready-to-render annotation workspace inspired by city-scene labeling."""
    return {
        "project": {
            "name": "Urban Traffic Dataset",
            "asset_name": "downtown-intersection.png",
            "status": "review",
        },
        "viewport": {
            "zoom": 150,
            "min_zoom": 50,
            "max_zoom": 400,
            "fit_mode": "fit",
        },
        "tools": [
            {"id": "select", "name": "Select", "shortcut": "V", "icon": "pointer"},
            {"id": "bbox", "name": "BBox", "shortcut": "B", "icon": "box"},
            {"id": "polygon", "name": "Polygon", "shortcut": "P", "icon": "polygon"},
            {"id": "contour", "name": "Contour", "shortcut": "C", "icon": "contour"},
            {"id": "cluster", "name": "Cluster", "shortcut": "M", "icon": "cluster"},
            {"id": "text", "name": "Text", "shortcut": "T", "icon": "text"},
            {"id": "brush", "name": "Brush", "shortcut": "R", "icon": "brush"},
            {"id": "settings", "name": "Settings", "shortcut": "", "icon": "gear"},
        ],
        "active_tool": "contour",
        "classes": [
            {"id": 1, "name": "Car", "shortcut": "B", "color": "#31d463", "kind": "BBox"},
            {"id": 2, "name": "Building", "shortcut": "P", "color": "#2e9eea", "kind": "Polygon"},
            {"id": 3, "name": "Tree", "shortcut": "C", "color": "#ef8b35", "kind": "Contour"},
            {"id": 4, "name": "Cluster", "shortcut": "M", "color": "#e6dc35", "kind": "Cluster"},
        ],
        "annotations": [
            {
                "id": "ID:12",
                "class_name": "Car",
                "tool": "bbox",
                "color": "#31d463",
                "label_x": 51,
                "label_y": 58,
                "points": [44, 62, 61, 62, 61, 72, 44, 72],
            },
            {
                "id": "ID:09",
                "class_name": "Building",
                "tool": "polygon",
                "color": "#2e9eea",
                "label_x": 72,
                "label_y": 22,
                "points": [66, 21, 80, 18, 88, 24, 86, 41, 77, 43, 68, 36],
            },
            {
                "id": "ID:07",
                "class_name": "Tree",
                "tool": "contour",
                "color": "#ef8b35",
                "label_x": 36,
                "label_y": 30,
                "points": [
                    24, 32, 28, 24, 35, 20, 45, 22, 50, 29, 49, 39,
                    42, 46, 32, 45, 25, 40,
                ],
            },
            {
                "id": "ID:08",
                "class_name": "Cluster",
                "tool": "cluster",
                "color": "#e6dc35",
                "label_x": 83,
                "label_y": 47,
                "points": [79, 47, 88, 45, 91, 52, 86, 59, 78, 56],
            },
            {
                "id": "ID:04",
                "class_name": "Car",
                "tool": "bbox",
                "color": "#31d463",
                "label_x": 34,
                "label_y": 50,
                "points": [26, 50, 40, 50, 40, 59, 26, 59],
            },
        ],
        "layers": [
            {"name": "BBox (8)", "visible": True, "locked": False, "color": "#31d463"},
            {"name": "Building (ID:04)", "visible": True, "locked": False, "color": "#2e9eea"},
            {"name": "Tree (ID:07)", "visible": True, "locked": False, "color": "#ef8b35"},
            {"name": "Cluster", "visible": True, "locked": False, "color": "#e6dc35"},
        ],
    }
