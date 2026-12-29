"""
Pure-Python Mind Map layout and scene builder for GNU Mau.
Generates balanced radial or right-hand Mind Map JSON scenes compatible
with FlowScene.__setstate__ in project_diagram_tab.py without requiring Qt.
"""

MINDMAP_ROOT_COLOR = "#3b82f6"
MINDMAP_BRANCH_COLORS = [
    "#10b981",  # Emerald
    "#f59e0b",  # Amber
    "#ec4899",  # Pink
    "#8b5cf6",  # Violet
    "#06b6d4",  # Cyan
    "#ef4444",  # Red
]


def _wrap_text_lines(text: str, max_chars_per_line: int) -> list[str]:
    lines = []
    for raw_line in (text or "").splitlines() or [""]:
        words = raw_line.split()
        if not words:
            lines.append("")
            continue
        cur = words[0]
        for w in words[1:]:
            if len(cur) + 1 + len(w) <= max_chars_per_line:
                cur += " " + w
            else:
                lines.append(cur)
                cur = w
        lines.append(cur)
    return lines or [""]


def compute_mindmap_node_size(text: str, level: int = 1) -> tuple[int, int]:
    """Estimate a clean (width, height) box for a MindMapNode without Qt."""
    clean = (text or "").strip() or "Idea"
    if level == 0:
        max_chars, min_w, max_w, pad_x, pad_y, line_h, min_h, char_w = 24, 175, 270, 32, 24, 22, 56, 8.2
    elif level == 1:
        max_chars, min_w, max_w, pad_x, pad_y, line_h, min_h, char_w = 26, 150, 245, 26, 20, 19, 44, 7.6
    else:
        max_chars, min_w, max_w, pad_x, pad_y, line_h, min_h, char_w = 28, 135, 230, 22, 16, 18, 38, 7.2

    lines = _wrap_text_lines(clean, max_chars)
    longest = max((len(line) for line in lines), default=1)
    width = int(max(min_w, min(max_w, longest * char_w + pad_x)))
    height = int(max(min_h, len(lines) * line_h + pad_y))
    return width, height


def _normalize_tree(node: dict, level: int = 0, branch_color: str = MINDMAP_ROOT_COLOR) -> dict:
    title = str(
        node.get("title")
        or node.get("text")
        or node.get("label")
        or node.get("name")
        or ("Central Idea" if level == 0 else "Idea")
    ).strip()

    raw_color = str(node.get("color") or "").strip()
    color = raw_color or branch_color
    w, h = compute_mindmap_node_size(title, level)

    raw_children = node.get("children") or []
    children = []
    for idx, child in enumerate(raw_children):
        if isinstance(child, str):
            child = {"title": child}
        if not isinstance(child, dict):
            continue
        child_color = (
            MINDMAP_BRANCH_COLORS[idx % len(MINDMAP_BRANCH_COLORS)]
            if level == 0
            else color
        )
        children.append(_normalize_tree(child, level + 1, child_color))

    return {
        "title": title,
        "level": level,
        "color": color,
        "w": w,
        "h": h,
        "children": children,
    }


def _measure_subtree_height(node: dict, v_gap: float, geom_pad_y: float = 24.0) -> float:
    visual_h = float(node["h"]) + geom_pad_y
    if not node["children"]:
        node["_subtree_h"] = visual_h
        return node["_subtree_h"]
    child_heights = [_measure_subtree_height(c, v_gap, geom_pad_y) for c in node["children"]]
    total = sum(child_heights) + v_gap * (len(child_heights) - 1)
    node["_subtree_h"] = max(visual_h, total)
    return node["_subtree_h"]


def _place_subtree(
    node: dict,
    x_edge: float,
    center_y: float,
    side: str,
    h_gap: float,
    v_gap: float,
    geom_pad_x: float,
    geom_pad_y: float,
    parent_id: str,
    nodes_out: list,
    conns_out: list,
    id_counter: list,
):
    nid = str(id_counter[0])
    id_counter[0] += 1

    w, h = float(node["w"]), float(node["h"])
    visual_w = w + geom_pad_x
    visual_h = h + geom_pad_y
    x = x_edge if side == "right" else x_edge - visual_w
    y = center_y - visual_h / 2.0

    nodes_out.append({
        "id": nid,
        "name": "MindMapNode",
        "position": {"x": round(x, 1), "y": round(y, 1)},
        "model_data": {
            "text": node["title"],
            "level": node["level"],
            "color": node["color"],
            "w": int(w),
            "h": int(h),
            "port_config": {},
        },
    })

    conns_out.append({
        "out_id": parent_id,
        "out_index": 0 if side == "right" else 1,
        "in_id": nid,
        "in_index": 0 if side == "right" else 1,
    })

    children = node["children"]
    if not children:
        return

    total_h = sum(c["_subtree_h"] for c in children) + v_gap * (len(children) - 1)
    cur_y = center_y - total_h / 2.0
    next_x_edge = (x + visual_w + h_gap) if side == "right" else (x - h_gap)

    for child in children:
        ch = child["_subtree_h"]
        child_center_y = cur_y + ch / 2.0
        _place_subtree(
            child, next_x_edge, child_center_y, side,
            h_gap, v_gap, geom_pad_x, geom_pad_y,
            nid, nodes_out, conns_out, id_counter,
        )
        cur_y += ch + v_gap


def build_mindmap_scene(tree: dict, layout: str = "radial") -> dict:
    """
    Build a FlowScene-compatible Mind Map dict from a nested tree structure:
    {"title": "Topic", "children": [{"title": "Branch", "children": [...]}]}
    """
    root = _normalize_tree(tree or {"title": "Mind Map"}, level=0, branch_color=MINDMAP_ROOT_COLOR)
    geom_pad_x = 40.0
    geom_pad_y = 24.0
    h_gap = 78.0
    v_gap = 22.0

    for c in root["children"]:
        _measure_subtree_height(c, v_gap, geom_pad_y)

    root_w, root_h = float(root["w"]), float(root["h"])
    root_visual_w = root_w + geom_pad_x
    root_visual_h = root_h + geom_pad_y
    root_id = "0"
    nodes_out = [{
        "id": root_id,
        "name": "MindMapNode",
        "position": {"x": round(-root_visual_w / 2.0, 1), "y": round(-root_visual_h / 2.0, 1)},
        "model_data": {
            "text": root["title"],
            "level": 0,
            "color": root["color"],
            "w": int(root_w),
            "h": int(root_h),
            "port_config": {},
        },
    }]
    conns_out = []
    id_counter = [1]

    children = root["children"]
    if layout == "radial" and len(children) >= 2:
        right_branches = [c for i, c in enumerate(children) if i % 2 == 0]
        left_branches = [c for i, c in enumerate(children) if i % 2 == 1]
    else:
        right_branches = children
        left_branches = []

    for side, branches in (("right", right_branches), ("left", left_branches)):
        if not branches:
            continue
        total_h = sum(b["_subtree_h"] for b in branches) + v_gap * (len(branches) - 1)
        cur_y = -total_h / 2.0
        x_edge = (root_visual_w / 2.0 + h_gap) if side == "right" else (-root_visual_w / 2.0 - h_gap)
        for branch in branches:
            bh = branch["_subtree_h"]
            _place_subtree(
                branch, x_edge, cur_y + bh / 2.0, side,
                h_gap, v_gap, geom_pad_x, geom_pad_y,
                root_id, nodes_out, conns_out, id_counter,
            )
            cur_y += bh + v_gap

    return {
        "type": "Mind Map",
        "nodes": nodes_out,
        "connections": conns_out,
    }
