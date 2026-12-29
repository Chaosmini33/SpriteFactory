"""NumPy RGBA PixelBuffer with seamless tiling, supersampling, and procedural helpers."""

from __future__ import annotations

import math
from typing import Iterable, Sequence

import numpy as np
from PIL import Image, ImageDraw

RGBA = tuple[int, int, int, int]


def clamp_byte(v: float | int) -> int:
    iv = int(round(v))
    if iv < 0:
        return 0
    if iv > 255:
        return 255
    return iv


def normalize_color(color: object) -> RGBA:
    """Convert a hex string, RGB/RGBA tuple/list, or integer into an RGBA 4-tuple."""
    if isinstance(color, str):
        return parse_hex_color(color)
    if isinstance(color, (tuple, list)):
        if len(color) == 3:
            return (clamp_byte(color[0]), clamp_byte(color[1]), clamp_byte(color[2]), 255)
        if len(color) == 4:
            return (clamp_byte(color[0]), clamp_byte(color[1]), clamp_byte(color[2]), clamp_byte(color[3]))
    raise ValueError(f"Invalid color value: {color!r}")


def parse_hex_color(text: str, alpha_override: int | None = None) -> RGBA:
    s = text.strip()
    if s.startswith("#"):
        s = s[1:]
    if len(s) == 3:
        r = int(s[0] * 2, 16)
        g = int(s[1] * 2, 16)
        b = int(s[2] * 2, 16)
        a = 255
    elif len(s) == 4:
        r = int(s[0] * 2, 16)
        g = int(s[1] * 2, 16)
        b = int(s[2] * 2, 16)
        a = int(s[3] * 2, 16)
    elif len(s) == 6:
        r = int(s[0:2], 16)
        g = int(s[2:4], 16)
        b = int(s[4:6], 16)
        a = 255
    elif len(s) == 8:
        r = int(s[0:2], 16)
        g = int(s[2:4], 16)
        b = int(s[4:6], 16)
        a = int(s[6:8], 16)
    else:
        raise ValueError(f"Invalid hex color: {text!r}")
    if alpha_override is not None:
        a = clamp_byte(alpha_override)
    return (r, g, b, a)


def mix_color(c1: object, c2: object, t: float) -> RGBA:
    a = normalize_color(c1)
    b = normalize_color(c2)
    tt = max(0.0, min(1.0, float(t)))
    inv = 1.0 - tt
    return (
        clamp_byte(a[0] * inv + b[0] * tt),
        clamp_byte(a[1] * inv + b[1] * tt),
        clamp_byte(a[2] * inv + b[2] * tt),
        clamp_byte(a[3] * inv + b[3] * tt),
    )


def darken_color(c: object, amount: float = 0.2) -> RGBA:
    r, g, b, a = normalize_color(c)
    factor = max(0.0, 1.0 - float(amount))
    return (clamp_byte(r * factor), clamp_byte(g * factor), clamp_byte(b * factor), a)


def lighten_color(c: object, amount: float = 0.2) -> RGBA:
    r, g, b, a = normalize_color(c)
    t = max(0.0, min(1.0, float(amount)))
    return (
        clamp_byte(r + (255 - r) * t),
        clamp_byte(g + (255 - g) * t),
        clamp_byte(b + (255 - b) * t),
        a,
    )


def with_alpha(c: object, a: float | int) -> RGBA:
    r, g, b, _ = normalize_color(c)
    if isinstance(a, float) and 0.0 <= a <= 1.0:
        alpha_b = clamp_byte(a * 255.0)
    else:
        alpha_b = clamp_byte(a)
    return (r, g, b, alpha_b)


def hash2(x: float | int, y: float | int, seed: float | int = 0) -> float:
    """Fast deterministic hash returning a float in [0.0, 1.0)."""
    xi = int(math.floor(x)) & 0xFFFFFFFF
    yi = int(math.floor(y)) & 0xFFFFFFFF
    si = int(math.floor(seed)) & 0xFFFFFFFF
    n = (xi * 374761393 + yi * 668265263 + si * 1442695041) & 0xFFFFFFFF
    n = ((n ^ (n >> 13)) * 1274126177) & 0xFFFFFFFF
    n = (n ^ (n >> 16)) & 0xFFFFFFFF
    return n / 4294967296.0


def _smoothstep(t: float) -> float:
    return t * t * (3.0 - 2.0 * t)


def noise2(x: float, y: float, seed: float | int = 0) -> float:
    """Smooth bilinear-interpolated 2D value noise in [0.0, 1.0)."""
    fx = float(x)
    fy = float(y)
    x0 = math.floor(fx)
    y0 = math.floor(fy)
    tx = _smoothstep(fx - x0)
    ty = _smoothstep(fy - y0)
    v00 = hash2(x0, y0, seed)
    v10 = hash2(x0 + 1, y0, seed)
    v01 = hash2(x0, y0 + 1, seed)
    v11 = hash2(x0 + 1, y0 + 1, seed)
    top = v00 + (v10 - v00) * tx
    bot = v01 + (v11 - v01) * tx
    return top + (bot - top) * ty


class PixelBuffer:
    """RGBA raster buffer supporting seamless wrapping and optional supersampling."""

    def __init__(self, width: int, height: int, seamless: bool = False, supersample: int = 1) -> None:
        if width <= 0 or height <= 0:
            raise ValueError(f"Canvas size must be positive, got {width}x{height}")
        if supersample < 1:
            raise ValueError(f"Supersample must be >= 1, got {supersample}")
        self.width = int(width)
        self.height = int(height)
        self.seamless = bool(seamless)
        self.supersample = int(supersample)
        self.rw = self.width * self.supersample
        self.rh = self.height * self.supersample
        self.data = np.zeros((self.rh, self.rw, 4), dtype=np.uint8)

    def copy(self) -> "PixelBuffer":
        clone = PixelBuffer.__new__(PixelBuffer)
        clone.width = self.width
        clone.height = self.height
        clone.seamless = self.seamless
        clone.supersample = self.supersample
        clone.rw = self.rw
        clone.rh = self.rh
        clone.data = self.data.copy()
        return clone

    def to_pil_image(self) -> Image.Image:
        img = Image.fromarray(self.data, mode="RGBA")
        if self.supersample > 1:
            img = img.resize((self.width, self.height), Image.Resampling.LANCZOS)
        return img

    def _blend_pixels(self, ys: np.ndarray, xs: np.ndarray, color: RGBA) -> None:
        if ys.size == 0 or xs.size == 0:
            return
        r, g, b, a = color
        if a <= 0:
            return
        if self.seamless:
            xs = np.mod(xs, self.rw)
            ys = np.mod(ys, self.rh)
        else:
            mask = (xs >= 0) & (xs < self.rw) & (ys >= 0) & (ys < self.rh)
            if not np.any(mask):
                return
            xs = xs[mask]
            ys = ys[mask]

        if a == 255:
            self.data[ys, xs, 0] = r
            self.data[ys, xs, 1] = g
            self.data[ys, xs, 2] = b
            self.data[ys, xs, 3] = 255
            return

        sa = a / 255.0
        dst = self.data[ys, xs].astype(np.float32)
        da = dst[:, 3] / 255.0
        out_a = sa + da * (1.0 - sa)
        safe_a = np.where(out_a > 1e-6, out_a, 1.0)
        out_r = (r * sa + dst[:, 0] * da * (1.0 - sa)) / safe_a
        out_g = (g * sa + dst[:, 1] * da * (1.0 - sa)) / safe_a
        out_b = (b * sa + dst[:, 2] * da * (1.0 - sa)) / safe_a
        self.data[ys, xs, 0] = np.clip(np.round(out_r), 0, 255).astype(np.uint8)
        self.data[ys, xs, 1] = np.clip(np.round(out_g), 0, 255).astype(np.uint8)
        self.data[ys, xs, 2] = np.clip(np.round(out_b), 0, 255).astype(np.uint8)
        self.data[ys, xs, 3] = np.clip(np.round(out_a * 255.0), 0, 255).astype(np.uint8)

    def clear(self, color: object = (0, 0, 0, 0)) -> None:
        r, g, b, a = normalize_color(color)
        self.data[:, :, 0] = r
        self.data[:, :, 1] = g
        self.data[:, :, 2] = b
        self.data[:, :, 3] = a

    def clear_rect(self, x: float, y: float, w: float, h: float) -> None:
        s = self.supersample
        x0 = int(math.floor(x * s))
        y0 = int(math.floor(y * s))
        rw = int(math.ceil(w * s))
        rh = int(math.ceil(h * s))
        if rw <= 0 or rh <= 0:
            return
        xs = np.arange(x0, x0 + rw, dtype=np.int32)
        ys = np.arange(y0, y0 + rh, dtype=np.int32)
        if self.seamless:
            xs = np.mod(xs, self.rw)
            ys = np.mod(ys, self.rh)
        else:
            xs = xs[(xs >= 0) & (xs < self.rw)]
            ys = ys[(ys >= 0) & (ys < self.rh)]
        if xs.size == 0 or ys.size == 0:
            return
        self.data[np.ix_(ys, xs)] = 0

    def set_pixel(self, x: float, y: float, color: object) -> None:
        col = normalize_color(color)
        if col[3] <= 0:
            return
        s = self.supersample
        px = int(math.floor(x * s))
        py = int(math.floor(y * s))
        if s == 1:
            if self.seamless:
                px %= self.rw
                py %= self.rh
            elif px < 0 or py < 0 or px >= self.rw or py >= self.rh:
                return
            if col[3] == 255:
                self.data[py, px, 0] = col[0]
                self.data[py, px, 1] = col[1]
                self.data[py, px, 2] = col[2]
                self.data[py, px, 3] = 255
            else:
                self._blend_pixels(np.array([py], dtype=np.int32), np.array([px], dtype=np.int32), col)
            return

        yy, xx = np.mgrid[py : py + s, px : px + s]
        self._blend_pixels(yy.ravel().astype(np.int32), xx.ravel().astype(np.int32), col)

    def rect(self, x: float, y: float, w: float, h: float, color: object) -> None:
        col = normalize_color(color)
        if col[3] <= 0:
            return
        s = self.supersample
        x0 = int(math.floor(x * s))
        y0 = int(math.floor(y * s))
        rw = int(math.floor(w * s))
        rh = int(math.floor(h * s))
        if rw <= 0 or rh <= 0:
            return
        if col[3] == 255 and not self.seamless:
            cx0 = max(0, x0)
            cy0 = max(0, y0)
            cx1 = min(self.rw, x0 + rw)
            cy1 = min(self.rh, y0 + rh)
            if cx1 > cx0 and cy1 > cy0:
                self.data[cy0:cy1, cx0:cx1, 0] = col[0]
                self.data[cy0:cy1, cx0:cx1, 1] = col[1]
                self.data[cy0:cy1, cx0:cx1, 2] = col[2]
                self.data[cy0:cy1, cx0:cx1, 3] = 255
            return
        yy, xx = np.mgrid[y0 : y0 + rh, x0 : x0 + rw]
        self._blend_pixels(yy.ravel().astype(np.int32), xx.ravel().astype(np.int32), col)

    def rect_outline(self, x: float, y: float, w: float, h: float, color: object) -> None:
        iw = int(round(w))
        ih = int(round(h))
        if iw <= 0 or ih <= 0:
            return
        self.hline(x, y, iw, color)
        if ih > 1:
            self.hline(x, y + ih - 1, iw, color)
        if ih > 2:
            self.vline(x, y + 1, ih - 2, color)
            if iw > 1:
                self.vline(x + iw - 1, y + 1, ih - 2, color)

    def hline(self, x: float, y: float, length: float, color: object) -> None:
        if length <= 0:
            return
        self.rect(x, y, length, 1, color)

    def vline(self, x: float, y: float, length: float, color: object) -> None:
        if length <= 0:
            return
        self.rect(x, y, 1, length, color)

    def line(self, x0: float, y0: float, x1: float, y1: float, color: object, thickness: int = 1) -> None:
        col = normalize_color(color)
        if col[3] <= 0:
            return
        s = self.supersample
        ix0 = int(round(x0 * s))
        iy0 = int(round(y0 * s))
        ix1 = int(round(x1 * s))
        iy1 = int(round(y1 * s))
        tw = max(1, int(thickness) * s)
        if tw > 1:
            pad = tw // 2 + 2
            min_x = min(ix0, ix1) - pad
            max_x = max(ix0, ix1) + pad
            min_y = min(iy0, iy1) - pad
            max_y = max(iy0, iy1) + pad
            bw = max_x - min_x + 1
            bh = max_y - min_y + 1
            if bw <= 0 or bh <= 0:
                return
            mask_img = Image.new("L", (bw, bh), 0)
            draw = ImageDraw.Draw(mask_img)
            sx0, sy0 = ix0 - min_x, iy0 - min_y
            sx1, sy1 = ix1 - min_x, iy1 - min_y
            draw.line([(sx0, sy0), (sx1, sy1)], fill=255, width=tw)
            r = tw / 2.0
            draw.ellipse([sx0 - r, sy0 - r, sx0 + r, sy0 + r], fill=255)
            draw.ellipse([sx1 - r, sy1 - r, sx1 + r, sy1 + r], fill=255)
            rel_y, rel_x = np.nonzero(np.asarray(mask_img) > 0)
            self._blend_pixels(rel_y.astype(np.int32) + min_y, rel_x.astype(np.int32) + min_x, col)
            return

        dx = abs(ix1 - ix0)
        sx = 1 if ix0 < ix1 else -1
        dy = -abs(iy1 - iy0)
        sy = 1 if iy0 < iy1 else -1
        err = dx + dy
        pts_x: list[int] = []
        pts_y: list[int] = []
        while True:
            pts_x.append(ix0)
            pts_y.append(iy0)
            if ix0 == ix1 and iy0 == iy1:
                break
            e2 = 2 * err
            if e2 >= dy:
                err += dy
                ix0 += sx
            if e2 <= dx:
                err += dx
                iy0 += sy
        self._blend_pixels(np.array(pts_y, dtype=np.int32), np.array(pts_x, dtype=np.int32), col)

    def circle(self, cx: float, cy: float, r: float, color: object) -> None:
        if r < 0:
            return
        col = normalize_color(color)
        if col[3] <= 0:
            return
        s = self.supersample
        scx = cx * s
        scy = cy * s
        sr = r * s
        x0 = int(math.floor(scx - sr))
        x1 = int(math.ceil(scx + sr))
        y0 = int(math.floor(scy - sr))
        y1 = int(math.ceil(scy + sr))
        if x1 < x0 or y1 < y0:
            return
        yy, xx = np.mgrid[y0 : y1 + 1, x0 : x1 + 1]
        mask = (xx - scx) ** 2 + (yy - scy) ** 2 <= sr * sr
        self._blend_pixels(yy[mask].astype(np.int32), xx[mask].astype(np.int32), col)

    def circle_outline(self, cx: float, cy: float, r: float, color: object) -> None:
        if r < 0:
            return
        col = normalize_color(color)
        if col[3] <= 0:
            return
        s = self.supersample
        scx = cx * s
        scy = cy * s
        sr = r * s
        x0 = int(math.floor(scx - sr - 1))
        x1 = int(math.ceil(scx + sr + 1))
        y0 = int(math.floor(scy - sr - 1))
        y1 = int(math.ceil(scy + sr + 1))
        yy, xx = np.mgrid[y0 : y1 + 1, x0 : x1 + 1]
        dist = np.sqrt((xx - scx) ** 2 + (yy - scy) ** 2)
        mask = np.abs(dist - sr) <= 0.55 * s
        self._blend_pixels(yy[mask].astype(np.int32), xx[mask].astype(np.int32), col)

    def ellipse(self, cx: float, cy: float, rx: float, ry: float, color: object) -> None:
        if rx <= 0 or ry <= 0:
            return
        col = normalize_color(color)
        if col[3] <= 0:
            return
        s = self.supersample
        scx = cx * s
        scy = cy * s
        srx = rx * s
        sry = ry * s
        x0 = int(math.floor(scx - srx - 1))
        x1 = int(math.ceil(scx + srx + 1))
        y0 = int(math.floor(scy - sry - 1))
        y1 = int(math.ceil(scy + sry + 1))
        yy, xx = np.mgrid[y0 : y1 + 1, x0 : x1 + 1]
        mask = ((xx - scx) / srx) ** 2 + ((yy - scy) / sry) ** 2 <= 1.0
        self._blend_pixels(yy[mask].astype(np.int32), xx[mask].astype(np.int32), col)

    def ellipse_outline(self, cx: float, cy: float, rx: float, ry: float, color: object) -> None:
        if rx <= 0 or ry <= 0:
            return
        col = normalize_color(color)
        if col[3] <= 0:
            return
        s = self.supersample
        scx = cx * s
        scy = cy * s
        srx = rx * s
        sry = ry * s
        x0 = int(math.floor(scx - srx - 1))
        x1 = int(math.ceil(scx + srx + 1))
        y0 = int(math.floor(scy - sry - 1))
        y1 = int(math.ceil(scy + sry + 1))
        yy, xx = np.mgrid[y0 : y1 + 1, x0 : x1 + 1]
        val = ((xx - scx) / srx) ** 2 + ((yy - scy) / sry) ** 2
        inner_rx = max(0.01, srx - s)
        inner_ry = max(0.01, sry - s)
        inner = ((xx - scx) / inner_rx) ** 2 + ((yy - scy) / inner_ry) ** 2
        mask = (val <= 1.0) & (inner > 1.0)
        self._blend_pixels(yy[mask].astype(np.int32), xx[mask].astype(np.int32), col)

    def poly(self, points: Sequence[Sequence[float]], color: object) -> None:
        if len(points) < 3:
            return
        col = normalize_color(color)
        if col[3] <= 0:
            return
        s = self.supersample
        scaled = [(float(p[0]) * s, float(p[1]) * s) for p in points]
        min_x = int(math.floor(min(p[0] for p in scaled)))
        max_x = int(math.ceil(max(p[0] for p in scaled)))
        min_y = int(math.floor(min(p[1] for p in scaled)))
        max_y = int(math.ceil(max(p[1] for p in scaled)))
        bw = max_x - min_x + 1
        bh = max_y - min_y + 1
        if bw <= 0 or bh <= 0:
            return
        mask_img = Image.new("L", (bw, bh), 0)
        draw = ImageDraw.Draw(mask_img)
        shifted = [(p[0] - min_x, p[1] - min_y) for p in scaled]
        draw.polygon(shifted, fill=255)
        mask_arr = np.asarray(mask_img) > 0
        rel_y, rel_x = np.nonzero(mask_arr)
        self._blend_pixels(rel_y.astype(np.int32) + min_y, rel_x.astype(np.int32) + min_x, col)

    def gradient_rect(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        c1: object,
        c2: object,
        direction: str = "v",
    ) -> None:
        col1 = normalize_color(c1)
        col2 = normalize_color(c2)
        s = self.supersample
        x0 = int(math.floor(x * s))
        y0 = int(math.floor(y * s))
        rw = int(math.floor(w * s))
        rh = int(math.floor(h * s))
        if rw <= 0 or rh <= 0:
            return
        if direction.lower().startswith("h"):
            steps = rw
            for i in range(steps):
                t = i / max(1, steps - 1)
                c = mix_color(col1, col2, t)
                xs = np.full(rh, x0 + i, dtype=np.int32)
                ys = np.arange(y0, y0 + rh, dtype=np.int32)
                self._blend_pixels(ys, xs, c)
        else:
            steps = rh
            for i in range(steps):
                t = i / max(1, steps - 1)
                c = mix_color(col1, col2, t)
                ys = np.full(rw, y0 + i, dtype=np.int32)
                xs = np.arange(x0, x0 + rw, dtype=np.int32)
                self._blend_pixels(ys, xs, c)

    def radial_glow(self, cx: float, cy: float, r: float, color: object) -> None:
        if r <= 0:
            return
        cr, cg, cb, ca = normalize_color(color)
        if ca <= 0:
            return
        s = self.supersample
        scx = cx * s
        scy = cy * s
        sr = r * s
        x0 = int(math.floor(scx - sr))
        x1 = int(math.ceil(scx + sr))
        y0 = int(math.floor(scy - sr))
        y1 = int(math.ceil(scy + sr))
        yy, xx = np.mgrid[y0 : y1 + 1, x0 : x1 + 1]
        dist = np.sqrt((xx - scx) ** 2 + (yy - scy) ** 2) / sr
        falloff = np.clip(1.0 - dist, 0.0, 1.0) ** 2
        mask = falloff > 0.004
        if not np.any(mask):
            return
        ys = yy[mask].astype(np.int32)
        xs = xx[mask].astype(np.int32)
        sa = (falloff[mask] * (ca / 255.0)).astype(np.float32)
        if self.seamless:
            xs = np.mod(xs, self.rw)
            ys = np.mod(ys, self.rh)
        else:
            bounds = (xs >= 0) & (xs < self.rw) & (ys >= 0) & (ys < self.rh)
            if not np.any(bounds):
                return
            xs = xs[bounds]
            ys = ys[bounds]
            sa = sa[bounds]
        dst = self.data[ys, xs].astype(np.float32)
        da = dst[:, 3] / 255.0
        out_a = sa + da * (1.0 - sa)
        safe_a = np.where(out_a > 1e-6, out_a, 1.0)
        self.data[ys, xs, 0] = np.clip(np.round((cr * sa + dst[:, 0] * da * (1.0 - sa)) / safe_a), 0, 255).astype(np.uint8)
        self.data[ys, xs, 1] = np.clip(np.round((cg * sa + dst[:, 1] * da * (1.0 - sa)) / safe_a), 0, 255).astype(np.uint8)
        self.data[ys, xs, 2] = np.clip(np.round((cb * sa + dst[:, 2] * da * (1.0 - sa)) / safe_a), 0, 255).astype(np.uint8)
        self.data[ys, xs, 3] = np.clip(np.round(out_a * 255.0), 0, 255).astype(np.uint8)

    def outline(self, color: object) -> None:
        col = normalize_color(color)
        if col[3] <= 0:
            return
        opaque = self.data[:, :, 3] > 0
        if not np.any(opaque):
            return
        s = self.supersample
        neighbors = np.zeros_like(opaque)
        if self.seamless:
            neighbors |= np.roll(opaque, s, axis=0)
            neighbors |= np.roll(opaque, -s, axis=0)
            neighbors |= np.roll(opaque, s, axis=1)
            neighbors |= np.roll(opaque, -s, axis=1)
        else:
            if s < self.rh:
                neighbors[s:, :] |= opaque[:-s, :]
                neighbors[:-s, :] |= opaque[s:, :]
            if s < self.rw:
                neighbors[:, s:] |= opaque[:, :-s]
                neighbors[:, :-s] |= opaque[:, s:]
        border = neighbors & (~opaque)
        ys, xs = np.nonzero(border)
        self._blend_pixels(ys.astype(np.int32), xs.astype(np.int32), col)

    def shadow(self, dx: float, dy: float, color: object = (6, 5, 12, 120)) -> None:
        """Render the current silhouette shifted by (dx, dy) behind existing pixels."""
        col = normalize_color(color)
        if col[3] <= 0:
            return
        opaque = self.data[:, :, 3] > 0
        if not np.any(opaque):
            return
        s = self.supersample
        sdx = int(round(dx * s))
        sdy = int(round(dy * s))
        # Build shadow layer then composite original on top
        bg = PixelBuffer(self.width, self.height, self.seamless, self.supersample)
        src_ys, src_xs = np.nonzero(opaque)
        bg._blend_pixels(src_ys.astype(np.int32) + sdy, src_xs.astype(np.int32) + sdx, col)
        bg.blit(self, 0, 0)
        self.data = bg.data

    def shift(self, dx: float, dy: float) -> None:
        s = self.supersample
        sdx = int(round(dx * s))
        sdy = int(round(dy * s))
        if sdx == 0 and sdy == 0:
            return
        if self.seamless:
            self.data = np.roll(self.data, shift=(sdy, sdx), axis=(0, 1))
            return
        out = np.zeros_like(self.data)
        sx0 = max(0, -sdx)
        sy0 = max(0, -sdy)
        sx1 = min(self.rw, self.rw - sdx)
        sy1 = min(self.rh, self.rh - sdy)
        if sx1 > sx0 and sy1 > sy0:
            dx0 = sx0 + sdx
            dy0 = sy0 + sdy
            out[dy0 : dy0 + (sy1 - sy0), dx0 : dx0 + (sx1 - sx0)] = self.data[sy0:sy1, sx0:sx1]
        self.data = out

    def flip_x(self) -> None:
        self.data = np.ascontiguousarray(self.data[:, ::-1, :])

    def flip_y(self) -> None:
        self.data = np.ascontiguousarray(self.data[::-1, :, :])

    def replace_color(self, old_color: object, new_color: object) -> None:
        oc = normalize_color(old_color)
        nc = normalize_color(new_color)
        if isinstance(old_color, str) and len(old_color.strip().lstrip("#")) in (3, 6):
            mask = (
                (self.data[:, :, 0] == oc[0])
                & (self.data[:, :, 1] == oc[1])
                & (self.data[:, :, 2] == oc[2])
                & (self.data[:, :, 3] > 0)
            )
        else:
            mask = (
                (self.data[:, :, 0] == oc[0])
                & (self.data[:, :, 1] == oc[1])
                & (self.data[:, :, 2] == oc[2])
                & (self.data[:, :, 3] == oc[3])
            )
        self.data[mask, 0] = nc[0]
        self.data[mask, 1] = nc[1]
        self.data[mask, 2] = nc[2]
        self.data[mask, 3] = nc[3]

    def blit(self, other: "PixelBuffer", dx: float = 0, dy: float = 0) -> None:
        s = self.supersample
        sdx = int(round(dx * s))
        sdy = int(round(dy * s))
        src_data = other.data
        if other.supersample != self.supersample:
            img = other.to_pil_image()
            if self.supersample > 1:
                img = img.resize((other.width * s, other.height * s), Image.Resampling.NEAREST)
            src_data = np.asarray(img, dtype=np.uint8)

        sh, sw = src_data.shape[:2]
        ys, xs = np.nonzero(src_data[:, :, 3] > 0)
        if ys.size == 0:
            return
        tx = xs.astype(np.int32) + sdx
        ty = ys.astype(np.int32) + sdy
        if self.seamless:
            tx = np.mod(tx, self.rw)
            ty = np.mod(ty, self.rh)
        else:
            mask = (tx >= 0) & (tx < self.rw) & (ty >= 0) & (ty < self.rh)
            if not np.any(mask):
                return
            ys = ys[mask]
            xs = xs[mask]
            tx = tx[mask]
            ty = ty[mask]

        src_px = src_data[ys, xs].astype(np.float32)
        sa = src_px[:, 3] / 255.0
        dst_px = self.data[ty, tx].astype(np.float32)
        da = dst_px[:, 3] / 255.0
        out_a = sa + da * (1.0 - sa)
        safe_a = np.where(out_a > 1e-6, out_a, 1.0)
        self.data[ty, tx, 0] = np.clip(np.round((src_px[:, 0] * sa + dst_px[:, 0] * da * (1.0 - sa)) / safe_a), 0, 255).astype(np.uint8)
        self.data[ty, tx, 1] = np.clip(np.round((src_px[:, 1] * sa + dst_px[:, 1] * da * (1.0 - sa)) / safe_a), 0, 255).astype(np.uint8)
        self.data[ty, tx, 2] = np.clip(np.round((src_px[:, 2] * sa + dst_px[:, 2] * da * (1.0 - sa)) / safe_a), 0, 255).astype(np.uint8)
        self.data[ty, tx, 3] = np.clip(np.round(out_a * 255.0), 0, 255).astype(np.uint8)
