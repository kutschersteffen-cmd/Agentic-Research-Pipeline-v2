"""Traces the outlines of the small marks from the black hole itself.

Light is followed the same way as in blackhole.js (Schwarzschild, horizon radius 1). For every point of the picture this
gives the disk radius and the angle that are seen there, once for the side of the disk that faces us (in front, and its
far side bent over the hole) and once for the other side, bent round the hole. A mark is made of bands between two radii.
Usage: python3 trace.py > ../marks.js
"""
import base64
import io
import json
import numpy as np
from contourpy import contour_generator
from PIL import Image

N = 420


def trace(tilt, roll, wide, aim=(0, 0)):
    axis = (np.arange(N) + .5) / N - .5
    x, y = np.meshgrid(axis * wide, axis * wide)
    x, y = x + aim[0], y + aim[1]
    x, y = np.cos(roll) * x + np.sin(roll) * y, -np.sin(roll) * x + np.cos(roll) * y
    b = np.hypot(x, y)
    fwd, up = -np.array([0, np.sin(tilt), np.cos(tilt)]), np.array([0, np.cos(tilt), -np.sin(tilt)])
    p = x[..., None] * np.array([1., 0, 0]) + y[..., None] * up - fwd * np.sqrt(np.maximum(400 - b * b, 1))[..., None]
    v = np.broadcast_to(fwd, p.shape).copy()
    h2 = (np.cross(p, v) ** 2).sum(-1)
    pull = lambda q: -1.5 * h2[..., None] * q / ((q * q).sum(-1) ** 2.5)[..., None]
    seen = np.full((2, 2, N, N), np.nan)  # side, (radius, angle)
    alive, a = np.ones((N, N), bool), pull(p)
    for _ in range(1500):
        r = np.sqrt((p * p).sum(-1))
        alive &= (r > 1.02) & ~((r > 21) & ((p * v).sum(-1) > 0))
        if not alive.any():
            break
        dt = np.where(alive, np.clip(r * .04, .02, .5), 0)[..., None]
        q = p
        p = p + v * dt + .5 * a * dt * dt
        a2 = np.where(alive[..., None], pull(p), 0)
        v, a = v + .5 * (a + a2) * dt, a2
        hit = alive & (q[..., 1] * p[..., 1] < 0)
        f = np.where(hit, q[..., 1] / np.where(hit, q[..., 1] - p[..., 1], 1), 0)[..., None]
        at = q + (p - q) * f
        for k in (0, 1):
            m = hit & np.isnan(seen[k, 0]) & ((v[..., 1] * fwd[1] > 0) == (k == 0))
            seen[k, 0][m], seen[k, 1][m] = np.hypot(at[..., 0], at[..., 2])[m], np.arctan2(at[..., 2], at[..., 0])[m]
    seen[1][:, b < 2.72] = np.nan  # the very edge of the hole belongs to the ring of light
    return seen


def thin(pts, tol):
    """Douglas-Peucker: drops points that lie closer than tol to the line."""
    keep, stack = {0, len(pts) - 1}, [(0, len(pts) - 1)]
    while stack:
        i, j = stack.pop()
        if j - i < 2:
            continue
        d, w = pts[j] - pts[i], pts[i + 1:j] - pts[i]
        n = np.hypot(*d)
        away = np.abs(d[0] * w[:, 1] - d[1] * w[:, 0]) / n if n > 1e-9 else np.hypot(w[:, 0], w[:, 1])
        k = int(away.argmax())
        if away[k] > tol:
            keep.add(i + 1 + k)
            stack += [(i, i + 1 + k), (i + 1 + k, j)]
    return pts[sorted(keep)]


def outline(z, lo, hi):
    axis = (np.arange(N) + .5) / N * 24
    gen = contour_generator(axis, 24 - axis, np.ma.masked_invalid(np.minimum(z, 60)), fill_type="OuterOffset")
    out = ""
    for pts, offs in zip(*gen.filled(lo, hi)):
        for i, j in zip(offs[:-1], offs[1:]):
            ring = pts[i:j]
            area = abs(np.sum(ring[:-1, 0] * ring[1:, 1] - ring[1:, 0] * ring[:-1, 1])) / 2
            if area > .12:
                out += "M" + "L".join(f"{px:.2f} {py:.2f}" for px, py in thin(ring, .018)[:-1]) + "Z"
    return out


def wheel(field):
    """The place on the colour wheel, as cosine and sine in the red and green of a small picture."""
    radius, angle = field[:, ::N // 60, ::N // 60]
    t = angle + radius * .11 * 2 * np.pi
    c = np.stack([np.cos(t), np.sin(t)], -1)
    c[~(radius < 12)] = np.nan
    while np.isnan(c).any():  # outside the disk the nearest colour goes on, so edges stay clean
        near = np.stack([np.roll(c, d, ax) for d, ax in ((1, 0), (-1, 0), (1, 1), (-1, 1))])
        ok = ~np.isnan(near)
        fill = np.where(ok, near, 0).sum(0) / np.maximum(ok.sum(0), 1)
        c = np.where(np.isnan(c) & ok.any(0), fill, c)
    img = np.zeros((*c.shape[:2], 3), np.uint8)
    img[..., :2] = np.round(c * 127 + 128)
    f = io.BytesIO()
    Image.fromarray(img).save(f, "PNG")
    return "data:image/png;base64," + base64.b64encode(f.getvalue()).decode()


# Per size: how much of space the mark shows, then the bands. Small sizes show less of the disk, so the core stays large.
VIEWS = {
    "classic": {"roll": .2, "sizes": {
        56: dict(tilt=.2, wide=15, front=[(2.9, 3.75), (4.05, 5.1), (5.45, 6.8)], under=[(2.9, 4.1), (4.6, 6.8)]),
        24: dict(tilt=.26, wide=12.6, front=[(3.15, 5.7)], under=[(3.15, 5.7)]),
        16: dict(tilt=.32, wide=11.2, front=[(3.4, 5.1)], under=[(3.3, 5.1)])}},
    "edge": {"roll": 0, "sizes": {
        56: dict(tilt=.06, wide=15, front=[(2.9, 3.75), (4.05, 5.1), (5.45, 6.8)], under=[(2.9, 3.75), (4.05, 5.1), (5.45, 6.8)]),
        24: dict(tilt=.09, wide=12.6, front=[(3.15, 5.7)], under=[(3.15, 5.7)]),
        16: dict(tilt=.1, wide=11.2, front=[(3.4, 5.1)], under=[(3.4, 5.1)])}},
    "below": {"roll": -.4, "sizes": {
        56: dict(tilt=-.5, wide=15, front=[(2.9, 3.9), (4.25, 5.3), (5.7, 6.8)], under=[]),
        24: dict(tilt=-.45, wide=12.8, front=[(3.15, 5.8)], under=[]),
        16: dict(tilt=-.42, wide=11.6, front=[(3.5, 5.3)], under=[])}},
    "close": {"roll": .32, "sizes": {
        56: dict(tilt=.15, wide=9.2, aim=(.9, .2), front=[(2.9, 3.6), (3.85, 4.7), (5, 6.6)], under=[(2.9, 3.9), (4.3, 6.6)]),
        24: dict(tilt=.2, wide=9.2, aim=(.8, .2), front=[(3.15, 6)], under=[(3.15, 5.4)]),
        16: dict(tilt=.28, wide=9.2, aim=(.6, .1), front=[(3.4, 5.6)], under=[])}},
}

if __name__ == "__main__":  # about a minute
    marks = {}
    for name, view in VIEWS.items():
        for size, s in view["sizes"].items():
            aim = s.get("aim", (0, 0))
            first, second = trace(s["tilt"], view["roll"], s["wide"], aim)
            k = 24 / s["wide"]
            marks.setdefault(name, {})[size] = dict(
                x=round(12 - aim[0] * k, 2), y=round(12 + aim[1] * k, 2), r=round(2.6 * k, 2), k=round(k, 3), roll=view["roll"], tilt=s["tilt"],
                hue=wheel(first), hueUnder=wheel(second),
                front="".join(outline(first[0], *b) for b in s["front"]),
                under="".join(outline(second[0], *b) for b in s["under"]))
    print("// Made by make/trace.py from the black hole itself. Units: a 24 by 24 square.\nconst TRACED = " + json.dumps(marks) + ";")
