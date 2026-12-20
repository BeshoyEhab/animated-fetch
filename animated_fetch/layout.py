"""A deliberately small columns/rows layout tree."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from .frame import Size


@dataclass(frozen=True)
class Rect:
    x: int
    y: int
    columns: int
    rows: int


@dataclass(frozen=True)
class Leaf:
    panel: str


@dataclass(frozen=True)
class Split:
    direction: str
    ratios: tuple[float, ...]
    children: tuple[LayoutNode, ...]


LayoutNode = Leaf | Split


def _normalized_ratios(ratios: tuple[float, ...], count: int) -> tuple[float, ...]:
    if len(ratios) != count:
        raise ValueError("ratios must match the number of children")
    values = tuple(max(0.0, float(value)) for value in ratios)
    total = sum(values)
    if total <= 0:
        return tuple(1.0 / count for _ in range(count))
    return tuple(value / total for value in values)


def _split_sizes(total: int, ratios: tuple[float, ...]) -> list[int]:
    total = max(0, total)
    sizes = [int(total * ratio) for ratio in ratios[:-1]]
    sizes.append(max(0, total - sum(sizes)))
    return [max(0, size) for size in sizes]


def parse_layout(data: dict) -> LayoutNode:
    """Parse a config layout dict into Leaf/Split nodes."""
    if not isinstance(data, dict):
        raise ValueError("layout must be a table")
    if "panel" in data:
        panel = data["panel"]
        if not isinstance(panel, str) or not panel:
            raise ValueError("layout.panel must be a non-empty string")
        return Leaf(panel)

    direction = data.get("type")
    if direction not in ("columns", "rows"):
        raise ValueError("layout.type must be 'columns' or 'rows'")
    children_data = data.get("children")
    if not isinstance(children_data, list) or not children_data:
        raise ValueError("layout.children must be a non-empty list")
    children = tuple(parse_layout(child) for child in children_data)
    ratios_data = data.get("ratios")
    if ratios_data is None:
        ratios = tuple(1.0 for _ in children)
    else:
        if not isinstance(ratios_data, list) or len(ratios_data) != len(children):
            raise ValueError("layout.ratios must match layout.children")
        ratios = tuple(float(value) for value in ratios_data)
    return Split(direction, _normalized_ratios(ratios, len(children)), children)


def _clamp_rect(rect: Rect) -> Rect:
    return Rect(
        max(0, rect.x),
        max(0, rect.y),
        max(0, rect.columns),
        max(0, rect.rows),
    )


def allocate_layout(node: LayoutNode, rect: Rect, gap: int = 0) -> dict[str, Rect]:
    """Assign a rectangle to every leaf in the layout tree."""
    rect = _clamp_rect(rect)
    if isinstance(node, Leaf):
        return {node.panel: rect}
    if not isinstance(node, Split):
        raise TypeError(f"unsupported layout node: {node!r}")

    if node.direction not in ("columns", "rows"):
        raise ValueError(f"unknown split direction: {node.direction}")
    sizes = _split_sizes(
        (rect.columns if node.direction == "columns" else rect.rows)
        - max(0, gap) * (len(node.children) - 1),
        _normalized_ratios(node.ratios, len(node.children)),
    )

    result: dict[str, Rect] = {}
    offset = rect.x if node.direction == "columns" else rect.y
    for child, size in zip(node.children, sizes, strict=True):
        if node.direction == "columns":
            child_rect = Rect(offset, rect.y, size, rect.rows)
        else:
            child_rect = Rect(rect.x, offset, rect.columns, size)
        result.update(allocate_layout(child, child_rect, gap))
        offset += size + max(0, gap)
    return result


def preferred_layout_size(
    node: LayoutNode,
    available: Size,
    panels: Mapping[str, object],
    gap: int = 0,
) -> Size:
    """Measure the natural size of a layout tree using its panels."""
    if isinstance(node, Leaf):
        panel = panels.get(node.panel)
        if panel is None or not hasattr(panel, "preferred_size"):
            return Size(0, 0)
        size = panel.preferred_size(available)
        return Size(max(0, size.columns), max(0, size.rows))

    if not isinstance(node, Split):
        raise TypeError(f"unsupported layout node: {node!r}")
    child_sizes = [
        preferred_layout_size(child, available, panels, gap) for child in node.children
    ]
    gap_total = max(0, gap) * (len(child_sizes) - 1)
    if node.direction == "columns":
        columns = sum(size.columns for size in child_sizes) + gap_total
        rows = max((size.rows for size in child_sizes), default=0)
    else:
        columns = max((size.columns for size in child_sizes), default=0)
        rows = sum(size.rows for size in child_sizes) + gap_total
    return Size(columns, rows)
