"""
Text / NER (Named Entity Recognition) Annotation Tool
=======================================================

Tool ID  : ``"text"``
Shortcut : ``T``
Icon     : Aa

What is a Text annotation?
---------------------------
A text annotation attaches a **transcription** and/or a **named entity tag**
to a rectangular region of an image.  It is used for:

1. **OCR / Transcription** — the user draws a box around a word or phrase and
   types the text they see.
2. **NER (Named Entity Recognition)** — the user additionally classifies the
   text region with an entity category (e.g. "PERSON", "ORG", "DATE").
3. **Document layout** — labeling regions of a scanned document
   (invoice, form, receipt) by their semantic role (header, total, etc.).

Typical use cases
-----------------
- Receipt / invoice digitisation (key-value pair extraction)
- Street-sign OCR training data
- Handwriting recognition datasets
- Information extraction from ID cards, forms, and medical reports
- NER in visual question-answering (VQA)

How the frontend creates a Text annotation
------------------------------------------
1. User picks the **Text** tool (shortcut ``T``).
2. User draws a tight bounding box around the text region (same drag UX
   as the BBox tool).
3. A **text input pop-up** (or inline edit field) appears so the user can
   type the transcription.
4. Optionally the user selects an NER entity label from a dropdown.
5. On save, the tool POSTs the box + text + entity to the API.

Data Format (the ``data`` field in an annotation row)
------------------------------------------------------
::

    {
        "x1": float,         # left edge   (0–100, % of image width)
        "y1": float,         # top edge    (0–100, % of image height)
        "x2": float,         # right edge
        "y2": float,         # bottom edge
        "text": "Hello",     # transcribed text (may be empty while in progress)
        "entity": "MISC"     # NER entity tag (optional, empty string = none)
    }

Common NER entity tags
----------------------
Standard CoNLL-2003 / spaCy tags:
- ``"PER"``  / ``"PERSON"``  — person name
- ``"ORG"``                  — organisation
- ``"LOC"``  / ``"GPE"``     — location / geopolitical entity
- ``"MISC"``                 — miscellaneous named entity
- ``""``     (empty string)  — no entity tag (plain transcription)

API Flow
--------
::

    Frontend  ──POST /api/v1/annotations/──►  annotations.py
                    body: {asset_id, label, tool:"text",
                           data:{"x1":10,"y1":20,"x2":50,"y2":30,
                                 "text":"Hello","entity":"ORG"}}
                                │
                                ▼
                    store.create_annotation()   ← services/store.py
                                │
                                ▼
                    <DATA_DIR>/annotations/<project_id>/<asset_id>.parquet

Exports
-------
- ``to_bbox_data()``   → extract the region as a :class:`BBoxData` (reuses BBox math)
- ``to_dict()``        → round-trips back to raw ``data`` dict
- ``to_spacy_ner()``   → spaCy ``(start_char, end_char, label)`` triple placeholder
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional


# ── Data class ────────────────────────────────────────────────────────────────

@dataclass
class TextData:
    """Validated geometry and content for a single text/NER annotation.

    Attributes
    ----------
    x1, y1 : float
        Top-left corner of the text region (percentage coordinates).
    x2, y2 : float
        Bottom-right corner of the text region (percentage coordinates).
    text : str
        The transcribed / annotated text string.  May be empty while the
        annotation is still being created.
    entity : str
        NER entity category, e.g. ``"PER"``, ``"ORG"``, ``"LOC"``.
        Empty string if no entity tag is assigned.
    """
    x1: float
    y1: float
    x2: float
    y2: float
    text: str = ""
    entity: str = ""

    @property
    def width_pct(self) -> float:
        """Width of the text region as a percentage of image width."""
        return self.x2 - self.x1

    @property
    def height_pct(self) -> float:
        """Height of the text region as a percentage of image height."""
        return self.y2 - self.y1

    @property
    def has_entity(self) -> bool:
        """``True`` if an NER entity tag has been assigned."""
        return bool(self.entity)

    @property
    def is_transcribed(self) -> bool:
        """``True`` if the text field is non-empty."""
        return bool(self.text.strip())


# ── Tool handler ──────────────────────────────────────────────────────────────

class TextTool:
    """Handler for text transcription and NER annotation operations.

    All methods are static — use as ``TextTool.validate(data)``.

    Called by
    ---------
    - ``app.tools.get_tool("text")`` → returns this class
    - Future OCR evaluation scripts, spaCy NER export pipelines, etc.

    Interaction model
    -----------------
    The user draws a bounding box (identical UX to ``BBoxTool``) and then
    enters the recognised text and/or NER label via a pop-up text field.
    Mouse hovering over the annotation shows a tooltip with the transcription.
    """

    TOOL_ID = "text"
    DISPLAY_NAME = "Text / NER"
    SHORTCUT = "T"
    COLOR_HEX = "#b040e0"
    MIN_SIZE_PCT = 0.1  # ignore regions smaller than 0.1% (accidental clicks)

    # Known NER tags (informational; not enforced — any string is accepted)
    KNOWN_ENTITY_TAGS: List[str] = [
        "PER", "PERSON",
        "ORG",
        "LOC", "GPE",
        "MISC",
        "DATE", "TIME",
        "MONEY", "PERCENT",
        "PRODUCT",
    ]

    # ── Validation ─────────────────────────────────────────────────────────

    @staticmethod
    def validate(data: Dict[str, Any]) -> TextData:
        """Validate and parse a raw ``data`` dict into a :class:`TextData`.

        The bounding-box coordinates follow the same rules as ``BBoxTool``:
        percentages in [0, 100], x2 > x1, y2 > y1.

        Parameters
        ----------
        data : dict
            Raw annotation ``data`` field.

        Returns
        -------
        TextData
            Parsed, validated text annotation.

        Raises
        ------
        ValueError
            If any required coordinate is missing, out of range, or the
            region is degenerate / too small.

        Example
        -------
        ::

            TextTool.validate({
                "x1": 10, "y1": 20, "x2": 40, "y2": 30,
                "text": "Invoice #1234",
                "entity": "ORG"
            })
        """
        required = ("x1", "y1", "x2", "y2")
        for key in required:
            if key not in data:
                raise ValueError(f"Text data missing required field: '{key}'")

        x1, y1, x2, y2 = (float(data[k]) for k in required)

        for name, val in (("x1", x1), ("y1", y1), ("x2", x2), ("y2", y2)):
            if not (0.0 <= val <= 100.0):
                raise ValueError(f"Text '{name}' must be 0–100, got {val}")

        if x2 <= x1:
            raise ValueError(f"Text x2 ({x2}) must be greater than x1 ({x1})")
        if y2 <= y1:
            raise ValueError(f"Text y2 ({y2}) must be greater than y1 ({y1})")

        width_pct = x2 - x1
        height_pct = y2 - y1
        if width_pct < TextTool.MIN_SIZE_PCT or height_pct < TextTool.MIN_SIZE_PCT:
            raise ValueError(
                f"Text region too small ({width_pct:.2f}×{height_pct:.2f}%). "
                f"Minimum size is {TextTool.MIN_SIZE_PCT}%."
            )

        return TextData(
            x1=x1, y1=y1, x2=x2, y2=y2,
            text=str(data.get("text", "")),
            entity=str(data.get("entity", "")),
        )

    # ── Geometry helpers ────────────────────────────────────────────────────

    @staticmethod
    def to_pixel_box(
        td: TextData, img_width: int, img_height: int
    ) -> Dict[str, float]:
        """Convert the text region to absolute pixel coordinates.

        Parameters
        ----------
        td : TextData
        img_width : int
        img_height : int

        Returns
        -------
        dict
            ``{"x1_px", "y1_px", "x2_px", "y2_px"}``
        """
        return {
            "x1_px": round(td.x1 / 100.0 * img_width, 2),
            "y1_px": round(td.y1 / 100.0 * img_height, 2),
            "x2_px": round(td.x2 / 100.0 * img_width, 2),
            "y2_px": round(td.y2 / 100.0 * img_height, 2),
        }

    # ── Export helpers ──────────────────────────────────────────────────────

    @staticmethod
    def to_spacy_ner(td: TextData) -> Optional[Dict[str, Any]]:
        """Return a spaCy-style NER annotation dict (for future NER export).

        Note: This is a **placeholder** — actual character offsets require the
        surrounding document text which is not stored at the annotation level.
        Returns ``None`` if no entity tag is set.

        Returns
        -------
        dict or None
            ``{"text": str, "label": str}`` if entity is set, else ``None``.
        """
        if not td.has_entity:
            return None
        return {"text": td.text, "label": td.entity}

    @staticmethod
    def to_dict(td: TextData) -> Dict[str, Any]:
        """Serialise a :class:`TextData` back to a plain ``data`` dict.

        Returns
        -------
        dict
            ``{"x1", "y1", "x2", "y2", "text", "entity"}``
        """
        return {
            "x1": td.x1, "y1": td.y1,
            "x2": td.x2, "y2": td.y2,
            "text": td.text,
            "entity": td.entity,
        }
