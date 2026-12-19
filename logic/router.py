"""Right-angle wire routing: cheapest path over the grid lines (A*)."""
import heapq

BEND = 30        # one bend is worth this many pixels of detour
CROSSING = 10    # crossing another net
OVERLAP = 500    # lying on, or bending on, another net: would look connected
BLOCKED = 2000   # through a part: only when there is no other way
MARGIN = 150     # how far outside the endpoints a detour may go

DIRECTIONS = [(1, 0), (0, 1), (-1, 0), (0, -1)]


def segment_hits(p, q, rect):
    """Does the axis-aligned segment p-q run through, or along the edge of, rect (l, t, r, b)?

    Merely touching the edge end-on is fine: that is how a wire meets a pin.
    """
    l, t, r, b = rect
    if p[1] == q[1]:
        return t <= p[1] <= b and max(min(p[0], q[0]), l) < min(max(p[0], q[0]), r)
    return l <= p[0] <= r and max(min(p[1], q[1]), t) < min(max(p[1], q[1]), b)


def _lines(a, b, grid):
    """Grid coordinates around a..b, plus a and b themselves so off-grid points stay reachable."""
    first = int((min(a, b) - MARGIN) // grid)
    last = int((max(a, b) + MARGIN) // grid) + 1
    return sorted({float(k * grid) for k in range(first, last + 1)} | {a, b})


def _cover(lines, xs, ys):
    """(edges, nodes, corners) of the routing grid occupied by polylines."""
    xi, yi = {x: i for i, x in enumerate(xs)}, {y: j for j, y in enumerate(ys)}
    edges, nodes, corners = set(), set(), set()
    for line in lines:
        corners.update((xi[x], yi[y]) for x, y in line if x in xi and y in yi)
        for p, q in zip(line, line[1:]):
            if p[1] == q[1] and p[1] in yi:
                on = [(i, yi[p[1]]) for i, x in enumerate(xs) if min(p[0], q[0]) <= x <= max(p[0], q[0])]
            elif p[0] == q[0] and p[0] in xi:
                on = [(xi[p[0]], j) for j, y in enumerate(ys) if min(p[1], q[1]) <= y <= max(p[1], q[1])]
            else:
                continue
            nodes.update(on)
            edges.update(frozenset(e) for e in zip(on, on[1:]))
    return edges, nodes, corners


def route(start, end, start_dir, end_dir, parts, own_wires, other_wires, grid):
    """Corner points of a right-angle path from start to end, both included.

    start_dir/end_dir: direction a pin faces, or None for a free point. parts: rects to avoid.
    own_wires (same net) may be shared, so branches follow the trunk; other_wires may only be crossed.
    """
    if start == end:
        return [start, end]
    xs, ys = _lines(start[0], end[0], grid), _lines(start[1], end[1], grid)
    own_edges, own_nodes, _ = _cover(own_wires, xs, ys)
    busy_edges, busy_nodes, busy_corners = _cover(other_wires, xs, ys)
    source = (xs.index(start[0]), ys.index(start[1]))
    goal = (xs.index(end[0]), ys.index(end[1]))
    middle = ((start[0] + end[0]) / 2, (start[1] + end[1]) / 2)

    def estimate(i, j):
        return 0.5 * (abs(xs[i] - end[0]) + abs(ys[j] - end[1]))  # 0.5: shared trunk costs half

    queue = [(estimate(*source), 0.0, source, start_dir)]
    best, came_from = {(source, start_dir): 0.0}, {}
    while queue:
        _, cost, node, heading = heapq.heappop(queue)
        state = (node, heading)
        if cost > best[state]:
            continue
        if node == goal:
            break
        i, j = node
        here = (xs[i], ys[j])
        for d in DIRECTIONS:
            nxt = (i + d[0], j + d[1])
            if not (0 <= nxt[0] < len(xs) and 0 <= nxt[1] < len(ys)):
                continue
            if heading == (-d[0], -d[1]) and node != source:
                continue
            there = (xs[nxt[0]], ys[nxt[1]])
            edge = frozenset((node, nxt))
            length = abs(there[0] - here[0]) + abs(there[1] - here[1])
            step = length / 2 if edge in own_edges else length
            if heading not in (None, d):
                # the tiny distance term centres the jog of a Z-shaped wire
                step += BEND + 0.01 * (abs(here[0] - middle[0]) + abs(here[1] - middle[1]))
                if node == source:
                    step += CROSSING
                elif node in busy_nodes and node not in own_nodes:
                    step += OVERLAP
            if edge in busy_edges:
                step += OVERLAP
            if any(segment_hits(here, there, part) for part in parts):
                step += BLOCKED
            if nxt == goal:
                if end_dir and d != (-end_dir[0], -end_dir[1]):
                    step += BEND + CROSSING
            elif nxt in busy_corners:
                step += OVERLAP
            elif nxt in busy_nodes:
                step += CROSSING
            new_cost = cost + step
            if new_cost < best.get((nxt, d), float("inf")):
                best[(nxt, d)] = new_cost
                came_from[(nxt, d)] = state
                heapq.heappush(queue, (new_cost + estimate(*nxt), new_cost, nxt, d))

    path = [end]
    while state in came_from:
        state = came_from[state]
        path.append((xs[state[0][0]], ys[state[0][1]]))
    path.reverse()
    corners = [p for a, p, b in zip(path, path[1:], path[2:]) if not (a[0] == p[0] == b[0] or a[1] == p[1] == b[1])]
    return [start] + corners + [end]
