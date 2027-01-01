from __future__ import annotations

import math
from collections import defaultdict

import numpy as np

_BLOCK, _PIVOTS, _PASSES, _RING = 1_000_000, 40, 8, 10


def _steps(start, starts, targets, size):
    """How many lines away every node is from the first one."""
    found, frontier, away = np.full(size, -1, np.int64), np.array([start]), 0
    found[start] = 0
    while len(frontier):
        away += 1
        low, count = starts[frontier], starts[frontier + 1] - starts[frontier]
        ends = np.cumsum(count)
        reached = targets[np.repeat(low - ends + count, count) + np.arange(ends[-1])] if ends[-1] else frontier[:0]
        frontier = np.unique(reached[found[reached] < 0])
        found[frontier] = away
    return found


def spread(size, edges, k):
    """Places for the nodes of one connected network without coordinates: what is many lines apart lies far apart."""
    if size < 3:
        return [i * k for i in range(size)], [0.0] * size
    a = np.array([e[0] for e in edges] + [e[1] for e in edges], np.int64)
    b = np.array([e[1] for e in edges] + [e[0] for e in edges], np.int64)
    order = np.argsort(a, kind="stable")
    starts, targets = np.concatenate(([0], np.cumsum(np.bincount(a, minlength=size)))), b[order]
    near, columns, pivot = np.full(size, np.iinfo(np.int64).max), [], 0
    for _ in range(min(_PIVOTS, size)):
        away = _steps(pivot, starts, targets, size)
        columns.append(away)
        near = np.minimum(near, away)
        pivot = int(np.argmax(near))
    d = np.stack(columns, 1).astype(float) ** 2
    centred = -0.5 * (d - d.mean(0) - d.mean(1, keepdims=True) + d.mean())
    values, vectors = np.linalg.eigh(centred.T @ centred)
    places = centred @ vectors[:, [-1, -2]]
    places *= np.where(places[np.abs(places).argmax(0), [0, 1]] < 0, -1, 1)
    places /= np.sqrt(np.maximum(np.abs(values[[-1, -2]]) ** 0.5, 1e-9))
    lengths = np.hypot(*(places[a] - places[b]).T)
    places *= k / max(float(np.median(lengths)), float(np.abs(places).max()) / (20 * math.sqrt(size)), 1e-9)
    return places[:, 0].tolist(), places[:, 1].tolist()


def _side(px, py, qx, qy, rx, ry):
    return (qx - px) * (ry - py) - (qy - py) * (rx - px)


def _cross(ax, ay, bx, by, cx, cy, dx, dy):
    return ((_side(ax, ay, bx, by, cx, cy) * _side(ax, ay, bx, by, dx, dy) < 0)
            & (_side(cx, cy, dx, dy, ax, ay) * _side(cx, cy, dx, dy, bx, by) < 0))


def crossings(X, Y, A, B):
    """How often each line is crossed by others that do not end at the same node."""
    x0, x1, y0, y1 = np.minimum(X[A], X[B]), np.maximum(X[A], X[B]), np.minimum(Y[A], Y[B]), np.maximum(Y[A], Y[B])
    order, count = np.argsort(x0, kind="stable"), np.zeros(len(A), np.int64)
    many = np.searchsorted(x0[order], x1[order], side="right") - np.arange(len(order)) - 1
    ends = np.cumsum(many)
    for low in range(0, int(ends[-1]) if len(ends) else 0, _BLOCK):
        pairs = np.arange(low, min(low + _BLOCK, ends[-1]))
        first = np.searchsorted(ends, pairs, side="right")
        e, o = order[first], order[first + 1 + pairs - ends[first] + many[first]]
        near = (y0[o] <= y1[e]) & (y1[o] >= y0[e])
        e, o = e[near], o[near]
        a, b, c, d = A[e], B[e], A[o], B[o]
        hit = _cross(X[a], Y[a], X[b], Y[b], X[c], Y[c], X[d], Y[d]) & (c != a) & (c != b) & (d != a) & (d != b)
        count += np.bincount(e[hit], minlength=len(A)) + np.bincount(o[hit], minlength=len(A))
    return count


def untangle(xs, ys, edges, k):
    """Moves stations to where fewer lines cross. Levels of one station (``weight`` below 1) stay together.
    A network that cannot be drawn flat keeps some crossings."""
    X, Y = np.array(xs, float), np.array(ys, float)
    pairs = sorted({(min(a, b), max(a, b)) for a, b, _ in edges})
    if not pairs:
        return
    A, B = (np.array([p[i] for p in pairs], np.int64) for i in (0, 1))
    head = list(range(len(X)))

    def root(i):
        while head[i] != i:
            head[i] = head[head[i]]
            i = head[i]
        return i
    for a, b, weight in edges:
        if weight < 1:
            head[root(max(a, b))] = root(min(a, b))
    unit, members = np.array([root(i) for i in range(len(X))]), defaultdict(list)
    for i, u in enumerate(unit.tolist()):
        members[u].append(i)
    around = defaultdict(list)
    for e, (a, b) in enumerate(pairs):
        for u in {int(unit[a]), int(unit[b])}:
            around[u].append(e)
    turns = np.arange(_RING) * 2 * math.pi / _RING
    ring = np.concatenate([np.stack((np.cos(turns + part), np.sin(turns + part)), 1) * k * size
                           for size, part in ((0.9, 0), (1.7, 0.26), (3, 0))])

    tried: dict[int, int] = {}
    for _ in range(_PASSES):
        crossed, better = crossings(X, Y, A, B), False
        if not crossed.any():
            break
        weight = {u: int(crossed[around[u]].sum()) for u in {int(unit[n]) for e in np.flatnonzero(crossed) for n in (A[e], B[e])}}
        for u in sorted(weight, key=lambda u: (-weight[u] / len(around[u]), u)):
            if tried.get(u) == weight[u]:
                continue
            tried[u] = weight[u]
            own, inside = np.array(around[u]), np.array(members[u])
            turned = unit[A[own]] != u
            near, far = np.where(turned, B[own], A[own]), np.where(turned, A[own], B[own])
            free = unit[far] != u
            own, near, far = own[free], near[free], far[free]
            if not len(own):
                continue
            cx, cy = X[inside].mean(), Y[inside].mean()
            middle = np.array([X[far].mean(), Y[far].mean()])
            spots = np.concatenate(([[cx, cy], middle], middle + ring, np.array([cx, cy]) + ring[:_RING]))
            fx, fy, reach = X[far], Y[far], k
            low_x, high_x = min(spots[:, 0].min(), fx.min()) - reach, max(spots[:, 0].max(), fx.max()) + reach
            low_y, high_y = min(spots[:, 1].min(), fy.min()) - reach, max(spots[:, 1].max(), fy.max()) + reach
            ax, ay, bx, by = X[A], Y[A], X[B], Y[B]
            others = np.flatnonzero((np.minimum(ax, bx) < high_x) & (np.maximum(ax, bx) > low_x) & (np.minimum(ay, by) < high_y)
                                    & (np.maximum(ay, by) > low_y) & (unit[A] != u) & (unit[B] != u))
            ax, ay, bx, by, oa, ob = ax[others], ay[others], bx[others], by[others], A[others], B[others]
            shares = (oa == far[:, None]) | (ob == far[:, None])
            beside = np.flatnonzero((X > low_x) & (X < high_x) & (Y > low_y) & (Y < high_y) & (unit != u))

            def rate(spots, dx, dy):
                nx, ny = spots[:, :1] + dx[None], spots[:, 1:] + dy[None]
                sx, sy = nx[:, :, None], ny[:, :, None]
                hits = (_cross(sx, sy, fx[None, :, None], fy[None, :, None], ax, ay, bx, by) & ~shares).sum((1, 2))
                if len(own) > 1:
                    mine = _cross(sx, sy, fx[None, :, None], fy[None, :, None], nx[:, None], ny[:, None], fx, fy)
                    hits = hits + (mine & (near[:, None] != near) & (far[:, None] != far)).sum((1, 2)) // 2
                room = np.hypot(spots[:, :1] - X[beside], spots[:, 1:] - Y[beside]).min(1) if len(beside) else np.full(len(spots), k)
                vx, vy = bx - ax, by - ay
                part = np.clip(((spots[:, :1] - ax) * vx + (spots[:, 1:] - ay) * vy) / (vx * vx + vy * vy + 1e-9), 0, 1)
                clear = np.hypot(spots[:, :1] - ax - part * vx, spots[:, 1:] - ay - part * vy).min(1) if len(others) else np.full(len(spots), k)
                length = np.hypot(nx - fx, ny - fy).sum(1) / k
                return hits + np.where(room < 0.55 * k, 50, 0) + np.where(clear < 0.25 * k, 0.6, 0) + length * 0.01
            dx, dy = X[near] - cx, Y[near] - cy
            worth = rate(spots, dx, dy)
            best, spot, sign = float(worth[0]), None, (1, 1)
            at = int(worth.argmin())
            if worth[at] < best - 0.3:
                best, spot = float(worth[at]), spots[at]
            if len(inside) > 1:
                here = spots[at:at + 1] if spot is not None else spots[:1]
                for turn in ((-1, 1), (1, -1), (-1, -1)):
                    value = float(rate(here, dx * turn[0], dy * turn[1])[0])
                    if value < best - 0.3:
                        best, spot, sign = value, here[0], turn
            if spot is None:
                continue
            X[inside], Y[inside] = spot[0] + (X[inside] - cx) * sign[0], spot[1] + (Y[inside] - cy) * sign[1]
            better = True
            tried.pop(u)
        if not better:
            break
    xs[:], ys[:] = X.tolist(), Y.tolist()
