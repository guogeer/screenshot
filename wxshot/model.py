"""Annotation data model."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Annotation:
    kind: str  # rect | ellipse | arrow | pen | mosaic | text
    color: str = "#ff3b30"
    width: float = 3.0
    x1: float = 0.0
    y1: float = 0.0
    x2: float = 0.0
    y2: float = 0.0
    points: list[tuple[float, float]] = field(default_factory=list)
    text: str = ""
    font_size: int = 18
