from animated_fetch.frame import Size
from animated_fetch.layout import (
    Leaf,
    Rect,
    Split,
    allocate_layout,
    parse_layout,
    preferred_layout_size,
)


class FakePanel:
    def __init__(self, width, height):
        self._size = Size(width, height)

    def preferred_size(self, available):
        return self._size


def test_two_columns_use_floor_left_and_remainder_right():
    node = Split("columns", (0.5, 0.5), (Leaf("left"), Leaf("right")))
    result = allocate_layout(node, Rect(0, 0, 80, 24), gap=3)
    assert result["left"] == Rect(0, 0, 38, 24)
    assert result["right"] == Rect(41, 0, 39, 24)
    assert result["left"].columns + 3 + result["right"].columns == 80


def test_nested_layout_does_not_overlap():
    node = Split(
        "columns",
        (0.5, 0.5),
        (
            Split("rows", (0.5, 0.5), (Leaf("top"), Leaf("bottom"))),
            Leaf("right"),
        ),
    )
    result = allocate_layout(node, Rect(0, 0, 80, 24), gap=3)
    assert result["top"] == Rect(0, 0, 38, 10)
    assert result["bottom"] == Rect(0, 13, 38, 11)
    assert result["right"] == Rect(41, 0, 39, 24)
    assert result["top"].y + result["top"].rows <= result["bottom"].y


def test_tiny_layout_clamps_to_zero():
    node = Split("columns", (1, 1, 1), (Leaf("a"), Leaf("b"), Leaf("c")))
    result = allocate_layout(node, Rect(0, 0, 1, 3), gap=3)
    assert all(rect.columns == 0 for rect in result.values())


def test_preferred_layout_size_for_columns():
    node = Split("columns", (0.5, 0.5), (Leaf("left"), Leaf("right")))
    panels = {"left": FakePanel(10, 5), "right": FakePanel(20, 7)}
    assert preferred_layout_size(node, Size(80, 24), panels, gap=3) == Size(33, 7)


def test_parse_layout_builds_leaf_and_split():
    node = parse_layout(
        {
            "type": "columns",
            "ratios": [1, 1],
            "children": [
                {"panel": "left"},
                {
                    "type": "rows",
                    "ratios": [0.7, 0.3],
                    "children": [{"panel": "top"}, {"panel": "bottom"}],
                },
            ],
        }
    )
    assert isinstance(node, Split)
    assert node.children[0] == Leaf("left")
    assert isinstance(node.children[1], Split)
    assert node.children[1].direction == "rows"
