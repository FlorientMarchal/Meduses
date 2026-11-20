"""Flow-map layout of a DAG: Python port of ``web/js/layout`` (same rules, same result).

One flow per edge, a cubic Bézier curve (two anchor and two control points), joined seamlessly at each node: at a
node, the flows of one side (incoming or outgoing) are stacked side by side across the flow direction, in the order
of their neighbours around the node, so that flows do not cross there (``worker.js``). Widths are the edge weights
(shares of the trajectories) times the magnitude scaling mu (``magnitude_scaling``, Section 4.3 of the paper).

Positions are on a plane (any unit; the web demo uses screen pixels, ``multi_obs`` km with y pointing down, as the
demo). ``nodes`` is the dictionary of ``to_node_dict``: {id: {id, lon, lat, time, weight, category, role,
children: {id: weight}, parents: {id: weight}}}, ``lon``/``lat`` holding the plane coordinates x/y.
"""

from __future__ import annotations

import math

DISTANCE = 0.25  # control point distance from its anchor, share of the distance from the anchor to the neighbour
ROOM_QUANTILE = 0.1  # magnitude scaling: quantile of the room between adjacent flows
TERMINAL_SCALE = 1.1  # terminal discs: diameter, times the total width of the node's flows


def to_node_dict(graph: dict) -> dict:
    """{id: node} with children/parents weight maps, from the pipeline graph ({nodes, edges})."""
    nodes = {
        n["id"]: {"id": n["id"], "lat": n["lat"], "lon": n["lon"], "time": n["time"], "weight": n["weight"],
                  "category": n.get("category"), "role": n.get("role"), "children": {}, "parents": {}}
        for n in graph["nodes"]
    }
    for e in graph["edges"]:
        nodes[e["source"]]["children"][e["target"]] = e["weight"]
        nodes[e["target"]]["parents"][e["source"]] = e["weight"]
    return nodes


def magnitude_scaling(nodes: dict, quantile: float = ROOM_QUANTILE) -> float:
    """mu: units of the node positions per unit of weight.

    Two flows adjacent at a vertex, along edges at an angle phi, leave it touching: they have room to separate if
    their half widths together fit between the far end of the shorter edge (of length L) and the direction of the
    other one, mu (weight_a + weight_b) / 2 <= L sin(min(phi, 90 deg)). mu is the ``quantile`` quantile, over all
    adjacent pairs, of the largest mu each one allows.
    """
    bounds = []
    for node in _ordered(nodes):
        for side in (node["children"], node["parents"]):
            neighbours = []
            for nid, weight in _ordered_items(side):
                if nid in nodes and weight > 0:
                    dx, dy = nodes[nid]["lon"] - node["lon"], nodes[nid]["lat"] - node["lat"]
                    neighbours.append((math.atan2(dy, dx), math.hypot(dx, dy), weight))
            neighbours.sort(key=lambda t: t[0])
            n = len(neighbours)
            if n < 2:
                continue

            # the flows of one side are stacked in polar order around the vertex, which starts after the widest
            # angular gap between them: behind the vertex, where no flow goes
            def gap(k):
                return neighbours[k + 1][0] - neighbours[k][0] if k + 1 < n else neighbours[0][0] + 2 * math.pi - neighbours[k][0]

            widest = 0
            for k in range(1, n):
                if gap(k) > gap(widest):
                    widest = k
            for i in range(1, n):
                k = (widest + i) % n
                a, b = neighbours[k], neighbours[(k + 1) % n]
                room = min(a[1], b[1]) * math.sin(min(gap(k), math.pi / 2))
                bounds.append(2 * room / (a[2] + b[2]))
    if not bounds:
        return 1.0
    bounds.sort()
    position = quantile * (len(bounds) - 1)
    k = math.floor(position)
    return bounds[k] + (position - k) * (bounds[k + 1] - bounds[k]) if k + 1 < len(bounds) else bounds[k]


def compute_flow_map(nodes: dict, width_factor: float | None = None) -> list[dict]:
    """The flows: [{points: [departure anchor, control, control, arrival anchor], weight, time, category}], each
    point {parentId, childId, point: [x, y], arrival}. Weights become widths (times ``width_factor``, by default
    ``magnitude_scaling(nodes)``). ``nodes`` is modified (weights scaled), as in the JS."""
    if width_factor is None:
        width_factor = magnitude_scaling(nodes)
    for node in nodes.values():
        node["weight"] *= width_factor
        for side in (node["children"], node["parents"]):
            for nid in side:
                side[nid] *= width_factor
    index = {}
    for node in _ordered(nodes):
        for part in _vertex_points(node, nodes):
            for p in part:  # keyed by edge, end (departure/arrival) and kind (anchor/control)
                index.setdefault((p["parentId"], p["childId"], p["arrival"], "anchorPoint" in p), p)
    flows = []
    for node in _ordered(nodes):
        for child, weight in _ordered_items(node["children"]):
            flow = {"points": [index.get((node["id"], child, False, False)), index.get((node["id"], child, False, True)),
                               index.get((node["id"], child, True, True)), index.get((node["id"], child, True, False))],
                    "weight": weight, "time": node["time"]}
            if node.get("category"):
                flow["category"] = node["category"]
            flows.append(flow)
    return flows


def terminal_shapes(flows: list[dict], scale: float = TERMINAL_SCALE) -> list[dict]:
    """Discs over the start and end nodes (where trajectories start and end): [{id, role, point, radius}], the point
    being the weighted mean of the node's anchor points (the node's position), the radius ``scale`` times half the
    total width of its flows."""
    ends: dict = {}

    def add(nid, point, weight, outgoing):
        e = ends.setdefault(nid, {"out": False, "in": False, "weight": 0.0, "x": 0.0, "y": 0.0})
        e["out" if outgoing else "in"] = True
        e["weight"] += weight
        e["x"] += point[0] * weight
        e["y"] += point[1] * weight

    for f in flows:
        weight = max(f["weight"], 1e-9)
        add(f["points"][0]["parentId"], f["points"][0]["point"], weight, True)
        add(f["points"][3]["childId"], f["points"][3]["point"], weight, False)
    return [{"id": nid, "role": "start" if e["out"] else "end", "point": [e["x"] / e["weight"], e["y"] / e["weight"]],
             "radius": scale * e["weight"] / 2}
            for nid, e in ends.items() if not (e["out"] and e["in"])]


# --- the points of the flows incident to one vertex (worker.js) ---

def _vertex_points(node: dict, nodes: dict) -> list[list[dict]]:
    """[anchor points, control points] of the incoming flows, then of the outgoing flows."""
    parents = [nodes[nid] for nid, _ in _ordered_items(node["parents"]) if nid in nodes]
    children = [nodes[nid] for nid, _ in _ordered_items(node["children"]) if nid in nodes]
    vertex = [node["lon"], node["lat"]]
    position = lambda n: [n["lon"], n["lat"]]
    if not parents and not children:
        return []
    if not children:  # leaf: the flow direction comes from the parents (barycentre weighted by the flows)
        bary = _barycenter([position(p) for p in parents], [p["children"][node["id"]] for p in parents])
        return _parent_points(node, parents, _vector(bary, vertex))
    if not parents:  # root: the flow direction goes to the children (barycentre weighted by the flows)
        bary = _barycenter([position(c) for c in children], [node["children"][c["id"]] for c in children])
        return _child_points(node, children, _vector(vertex, bary))
    # intermediate: the tangent at the vertex of the parabola through the parents, the vertex and the children
    # (barycentres weighted by inverse distance), the C^2 junction of two quadratic Bézier curves
    inverse = lambda n: 1 / max(_distance(position(n), vertex), 1e-300)
    parents_bary = _barycenter([position(p) for p in parents], [inverse(p) for p in parents])
    children_bary = _barycenter([position(c) for c in children], [inverse(c) for c in children])
    scale = _distance(parents_bary, vertex) + _distance(vertex, children_bary)
    flow = next((v for v in (_vector(parents_bary, children_bary), _vector(parents_bary, vertex),
                             _vector(vertex, children_bary)) if math.hypot(*v) > 1e-9 * scale), [1.0, 0.0])
    return _parent_points(node, parents, _normalize(flow)) + _child_points(node, children, _normalize(flow))


def _parent_points(node, parents, flow):
    return _stacked_points(node, parents, _invert(flow), lambda p: p["children"][node["id"]], True)


def _child_points(node, children, flow):
    return _stacked_points(node, children, flow, lambda c: node["children"][c["id"]], False)


def _stacked_points(node, neighbours, heading, weight_of, arrival):
    """Anchor and control points of the flows between ``node`` and its ``neighbours`` (parents or children), stacked
    side by side across the flow direction at the node, in the order of the neighbours around it. ``heading`` points
    from the node towards the neighbours."""
    ids = (lambda nb: (nb["id"], node["id"])) if arrival else (lambda nb: (node["id"], nb["id"]))
    vertex = [node["lon"], node["lat"]]

    def anchor(nb, point):
        parent_id, child_id = ids(nb)
        return {"parentId": parent_id, "childId": child_id, "point": list(point), "arrival": arrival}

    def control(nb, anchor_point):
        distance = _distance(anchor_point["point"], [nb["lon"], nb["lat"]]) * DISTANCE
        parent_id, child_id = ids(nb)
        return {"parentId": parent_id, "childId": child_id, "point": _place(anchor_point["point"], heading, distance),
                "anchorPoint": anchor_point, "arrival": arrival}

    if len(neighbours) == 1:
        a = anchor(neighbours[0], vertex)
        return [[a], [control(neighbours[0], a)]]
    # the segment across the flow direction, as wide as the node; polar angles are measured from the inverse of the
    # heading, so that the order of the neighbours around the node starts behind it, where no flow goes
    reference = _invert(heading)
    normal = [-heading[1], heading[0]]
    ends = _polar_sorted([_place(vertex, normal, node["weight"] / 2), _place(vertex, _invert(normal), node["weight"] / 2)],
                         reference, vertex, lambda p: p)
    normal_vector = _vector(ends[0], ends[1])
    edge_point = ends[0]
    anchors, controls = [], []
    for nb in _polar_sorted(neighbours, reference, vertex, lambda n: [n["lon"], n["lat"]]):
        half = weight_of(nb) / 2
        a = anchor(nb, _place(edge_point, normal_vector, half))
        anchors.append(a)
        controls.append(control(nb, a))
        edge_point = _place(edge_point, normal_vector, half * 2)
    return [anchors, controls]


# --- geometry (geometryUtils.js) ---

def _ordered(nodes: dict):
    """Nodes in the order of a JS object's values: integer keys ascending."""
    return [nodes[k] for k in sorted(nodes, key=_js_key)]


def _ordered_items(mapping: dict):
    return [(k, mapping[k]) for k in sorted(mapping, key=_js_key)]


def _js_key(k):
    return (0, int(k), "") if isinstance(k, int) or (isinstance(k, str) and k.isdigit()) else (1, 0, str(k))


def _barycenter(points, weights):
    total = sum(weights)
    return [sum(p[0] * w for p, w in zip(points, weights)) / total, sum(p[1] * w for p, w in zip(points, weights)) / total]


def _vector(a, b):
    return [b[0] - a[0], b[1] - a[1]]


def _distance(a, b):
    return math.sqrt((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2)


def _normalize(v):
    m = math.sqrt(v[0] * v[0] + v[1] * v[1])
    return [0.0, 0.0] if m == 0 else [v[0] / m, v[1] / m]


def _invert(v):
    return [-v[0], -v[1]]


def _place(origin, vector, distance):
    u = _normalize(vector)
    return [origin[0] + u[0] * distance, origin[1] + u[1] * distance]


def _polar_angle(point, reference, center):
    v = _vector(center, point)
    angle = math.atan2(v[1], v[0]) - math.atan2(reference[1], reference[0])
    if angle < 0:
        angle += 2 * math.pi
    return angle * 180 / math.pi


def _polar_sorted(items, reference, center, position):
    """``items`` sorted by polar angle around ``center``, from the direction of ``reference`` (stable)."""
    return [item for _, item in sorted(((_polar_angle(position(i), reference, center), i) for i in items),
                                       key=lambda t: t[0])]
