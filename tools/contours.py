"""Generate an orienteering-map style contour background as a single-colour SVG.

The terrain is a deterministic sum of random hills and valleys. Contours come from
marching squares; segments are joined into polylines, simplified and written as
SVG paths. Every fifth contour is an index contour and is drawn thicker, as on
orienteering maps.

Usage, from the repository root: python3 tools/contours.py contours.svg
The page uses the SVG as a mask, so its colour and opacity are set in style.css.
"""
import math
import random
import sys

WIDTH, HEIGHT = 1600, 1000
NX, NY = 320, 200
LEVELS = 36
SEED = 20261226


def terrain():
    rng = random.Random(SEED)
    bumps = []
    for _ in range(26):
        bumps.append((
            rng.uniform(-0.1, 1.1) * WIDTH,
            rng.uniform(-0.1, 1.1) * HEIGHT,
            rng.uniform(90, 330),
            rng.uniform(90, 330),
            rng.uniform(0, math.pi),
            rng.choice((1, 1, 1, -1)) * rng.uniform(0.4, 1.0),
        ))
    for _ in range(70):
        bumps.append((
            rng.uniform(0, 1) * WIDTH,
            rng.uniform(0, 1) * HEIGHT,
            rng.uniform(22, 60),
            rng.uniform(22, 60),
            rng.uniform(0, math.pi),
            rng.choice((1, -1)) * rng.uniform(0.05, 0.13),
        ))
    waves = [(rng.uniform(0.002, 0.006), rng.uniform(0, 2 * math.pi), rng.uniform(0, 2 * math.pi), rng.uniform(0.08, 0.18)) for _ in range(3)]

    def height(x, y):
        value = 0.0
        for cx, cy, sx, sy, angle, amp in bumps:
            dx, dy = x - cx, y - cy
            u = dx * math.cos(angle) + dy * math.sin(angle)
            v = -dx * math.sin(angle) + dy * math.cos(angle)
            value += amp * math.exp(-(u * u) / (2 * sx * sx) - (v * v) / (2 * sy * sy))
        for freq, phase, direction, amp in waves:
            value += amp * math.sin(freq * (x * math.cos(direction) + y * math.sin(direction)) + phase)
        return value

    xs = [WIDTH * i / NX for i in range(NX + 1)]
    ys = [HEIGHT * j / NY for j in range(NY + 1)]
    grid = [[height(x, y) for x in xs] for y in ys]
    return xs, ys, grid


def contour_segments(xs, ys, grid, level):
    def point(key):
        kind, i, j = key
        if kind == "h":
            a, b = grid[j][i], grid[j][i + 1]
            t = (level - a) / (b - a)
            return xs[i] + t * (xs[i + 1] - xs[i]), ys[j]
        a, b = grid[j][i], grid[j + 1][i]
        t = (level - a) / (b - a)
        return xs[i], ys[j] + t * (ys[j + 1] - ys[j])

    segments = []
    for j in range(NY):
        for i in range(NX):
            tl, tr = grid[j][i], grid[j][i + 1]
            br, bl = grid[j + 1][i + 1], grid[j + 1][i]
            code = (tl > level) * 8 + (tr > level) * 4 + (br > level) * 2 + (bl > level)
            if code in (0, 15):
                continue
            top, right = ("h", i, j), ("v", i + 1, j)
            bottom, left = ("h", i, j + 1), ("v", i, j)
            centre = (tl + tr + br + bl) / 4 > level
            table = {
                1: [(left, bottom)], 2: [(bottom, right)], 3: [(left, right)],
                4: [(top, right)], 6: [(top, bottom)], 7: [(left, top)],
                8: [(left, top)], 9: [(top, bottom)], 11: [(top, right)],
                12: [(left, right)], 13: [(bottom, right)], 14: [(left, bottom)],
                5: [(left, top), (bottom, right)] if not centre else [(left, bottom), (top, right)],
                10: [(left, bottom), (top, right)] if not centre else [(left, top), (bottom, right)],
            }
            segments.extend(table[code])
    return segments, point


def join(segments):
    neighbours = {}
    for a, b in segments:
        neighbours.setdefault(a, []).append(b)
        neighbours.setdefault(b, []).append(a)
    seen = set()
    lines = []
    starts = [k for k, v in neighbours.items() if len(v) == 1] + list(neighbours)
    for start in starts:
        if start in seen:
            continue
        line = [start]
        seen.add(start)
        current = start
        while True:
            nxt = next((n for n in neighbours[current] if n not in seen), None)
            if nxt is None:
                break
            line.append(nxt)
            seen.add(nxt)
            current = nxt
        if len(neighbours[start]) == 2 and start in neighbours[current] and len(line) > 2:
            line.append(start)
        lines.append(line)
    return lines


def simplify(points, epsilon):
    if len(points) < 3:
        return points
    (x0, y0), (x1, y1) = points[0], points[-1]
    dx, dy = x1 - x0, y1 - y0
    norm = math.hypot(dx, dy) or 1e-9
    best, index = 0.0, 0
    for k in range(1, len(points) - 1):
        px, py = points[k]
        dist = abs(dy * (px - x0) - dx * (py - y0)) / norm if norm > 1e-6 else math.hypot(px - x0, py - y0)
        if dist > best:
            best, index = dist, k
    if best <= epsilon:
        return [points[0], points[-1]]
    return simplify(points[: index + 1], epsilon)[:-1] + simplify(points[index:], epsilon)


def smooth(points, closed):
    if len(points) < 3:
        return points
    out = [] if closed else [points[0]]
    rng = range(len(points) - (1 if closed else 1))
    for k in rng:
        (ax, ay), (bx, by) = points[k], points[k + 1]
        out.append((0.75 * ax + 0.25 * bx, 0.75 * ay + 0.25 * by))
        out.append((0.25 * ax + 0.75 * bx, 0.25 * ay + 0.75 * by))
    if closed:
        out.append(out[0])
    else:
        out.append(points[-1])
    return out


def path_data(points):
    return "M" + " ".join(f"{x:.1f} {y:.1f}" for x, y in points)


def main(out_path):
    xs, ys, grid = terrain()
    flat = [v for row in grid for v in row]
    low, high = min(flat), max(flat)
    thin, thick = [], []
    for k in range(1, LEVELS):
        level = low + (high - low) * k / LEVELS
        segments, point = contour_segments(xs, ys, grid, level)
        for line in join(segments):
            pts = [point(key) for key in line]
            if len(pts) < 4:
                continue
            closed = line[0] == line[-1]
            pts = smooth(simplify(pts, 1.2), closed)
            (thick if k % 5 == 0 else thin).append(path_data(pts))
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" preserveAspectRatio="xMidYMid slice">'
        '<g fill="none" stroke="#000" stroke-linejoin="round" stroke-linecap="round">'
        f'<path stroke-width="1.1" d="{" ".join(thin)}"/>'
        f'<path stroke-width="2.2" d="{" ".join(thick)}"/>'
        "</g></svg>\n"
    )
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(svg)
    print(f"{len(thin)} thin and {len(thick)} index contours, {len(svg)} bytes")


main(sys.argv[1])
