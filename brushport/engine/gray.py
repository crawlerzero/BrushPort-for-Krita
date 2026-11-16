# BrushPort for Krita - brings Photoshop, Procreate and Clip Studio Paint brushes into Krita.
# Copyright (C) 2026 Sam
#
# This program is free software: you can redistribute it and/or modify it under
# the terms of the GNU General Public License as published by the Free Software
# Foundation, either version 3 of the License, or (at your option) any later version.
#
# This program is distributed in the hope that it will be useful, but WITHOUT ANY
# WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS FOR A
# PARTICULAR PURPOSE. See the GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License along with this
# program. If not, see <https://www.gnu.org/licenses/>.

# Gray images: 8-bit "paint amount" (255 = full paint). Heavy pixel work goes through Qt (fast C++),
# the rest uses bytes operations so it stays quick inside Krita's Python.
import math
try:
    from PyQt5.QtGui import QImage, QPainter, QColor
    from PyQt5.QtCore import Qt, QByteArray, QBuffer, QIODevice
except ImportError:  # Krita 6 (Qt6)
    from PyQt6.QtGui import QImage, QPainter, QColor
    from PyQt6.QtCore import Qt, QByteArray, QBuffer, QIODevice

FMT_GRAY = getattr(QImage, 'Format_Grayscale8', None) or QImage.Format.Format_Grayscale8
FMT_ARGB = getattr(QImage, 'Format_ARGB32', None) or QImage.Format.Format_ARGB32
FMT_ARGB_PRE = getattr(QImage, 'Format_ARGB32_Premultiplied', None) or QImage.Format.Format_ARGB32_Premultiplied
SMOOTH = getattr(Qt, 'SmoothTransformation', None) or Qt.TransformationMode.SmoothTransformation
IGNORE = getattr(Qt, 'IgnoreAspectRatio', None) or Qt.AspectRatioMode.IgnoreAspectRatio
INVERT_RGB = getattr(QImage, 'InvertRgb', None) or QImage.InvertMode.InvertRgb
COMP_DST_IN = getattr(QPainter, 'CompositionMode_DestinationIn', None) or QPainter.CompositionMode.CompositionMode_DestinationIn
INV_TABLE = bytes(range(255, -1, -1))


class Gray:
    __slots__ = ('w', 'h', 'data')

    def __init__(self, w, h, data):
        self.w, self.h, self.data = int(w), int(h), bytes(data)

    # ---- Qt bridges
    def to_qimage(self):
        img = QImage(self.data, self.w, self.h, self.w, FMT_GRAY)
        return img.copy()

    @staticmethod
    def from_qimage(img):
        if img.format() != FMT_GRAY:
            img = img.convertToFormat(FMT_GRAY)
        w, h, bpl = img.width(), img.height(), img.bytesPerLine()
        ptr = img.constBits()
        try:
            ptr.setsize(bpl * h)
            raw = bytes(ptr)
        except AttributeError:  # PyQt6 voidptr
            raw = bytes(ptr.asstring(bpl * h))
        if bpl == w:
            return Gray(w, h, raw)
        return Gray(w, h, b''.join(raw[y * bpl:y * bpl + w] for y in range(h)))

    def mean(self):
        return sum(self.data) / max(1, len(self.data))


def _argb(img):
    return img.convertToFormat(FMT_ARGB)


def _has_alpha(img):
    if not img.hasAlphaChannel():
        return False
    a = alpha_plane(img)
    return a.data.count(255) != len(a.data)


def alpha_plane(img):
    img = img.convertToFormat(getattr(QImage, 'Format_Alpha8', None) or QImage.Format.Format_Alpha8)
    w, h, bpl = img.width(), img.height(), img.bytesPerLine()
    ptr = img.constBits()
    try:
        ptr.setsize(bpl * h); raw = bytes(ptr)
    except AttributeError:
        raw = bytes(ptr.asstring(bpl * h))
    if bpl != w:
        raw = b''.join(raw[y * bpl:y * bpl + w] for y in range(h))
    return Gray(w, h, raw)


def _over_black(img):
    # premultiply onto black: result luma = luma * alpha
    out = QImage(img.width(), img.height(), FMT_ARGB_PRE)
    out.fill(QColor(0, 0, 0, 255))
    p = QPainter(out); p.drawImage(0, 0, img); p.end()
    return Gray.from_qimage(out)


def decode_image(data):
    img = QImage.fromData(QByteArray(bytes(data)))
    if img.isNull():
        raise ValueError('Not a readable image')
    return img


def to_gray(img, mode='luma'):
    """mode 'luma': brightness is paint (Procreate). mode 'alpha': alpha * darkness (stamps)."""
    img = _argb(img)
    has_a = _has_alpha(img)
    if not has_a:
        return Gray.from_qimage(img)
    if mode == 'alpha':
        inv = img.copy(); inv.invertPixels(INVERT_RGB)
        g = _over_black(inv)
        a = alpha_plane(img)
        # white-on-transparent stamp: fall back to alpha only
        if sum(a.data) > 0 and sum(g.data) < sum(a.data) * 0.15:
            return a
        return g
    return _over_black(img)


def invert(g):
    return Gray(g.w, g.h, g.data.translate(INV_TABLE))


def resize(g, nw, nh):
    nw = max(1, int(round(nw))); nh = max(1, int(round(nh)))
    if nw == g.w and nh == g.h:
        return g
    return Gray.from_qimage(g.to_qimage().scaled(nw, nh, IGNORE, SMOOTH))


def trim(g, thr=0):
    w, h, d = g.w, g.h, g.data
    rows = [d[y * w:(y + 1) * w] for y in range(h)]
    hit = [y for y in range(h) if max(rows[y]) > thr]
    if not hit:
        return g
    y0, y1 = hit[0], hit[-1]
    x0, x1 = w, -1
    for y in range(y0, y1 + 1):
        r = rows[y]
        if max(r) <= thr:
            continue
        # first / last column above threshold in this row
        for x in range(0, min(x0, w)):
            if r[x] > thr:
                x0 = x; break
        for x in range(w - 1, x1, -1):
            if r[x] > thr:
                x1 = x; break
    x0 = max(0, x0 - 1); y0 = max(0, y0 - 1); x1 = min(w - 1, x1 + 1); y1 = min(h - 1, y1 + 1)
    nw, nh = x1 - x0 + 1, y1 - y0 + 1
    if nw == w and nh == h:
        return g
    return Gray(nw, nh, b''.join(rows[y][x0:x1 + 1] for y in range(y0, y1 + 1)))


def fit_max(g, mx=2500):
    m = max(g.w, g.h)
    if m <= mx:
        return g
    s = mx / m
    return resize(g, g.w * s, g.h * s)


def round_tip(size=100, hardness=1.0):
    r = size / 2.0
    inner = r * max(0.0, min(0.999, hardness))
    out = bytearray(size * size)
    for y in range(size):
        dy = y + 0.5 - r
        for x in range(size):
            dist = math.hypot(x + 0.5 - r, dy)
            if hardness >= 0.98:
                v = max(0.0, min(1.0, r - dist + 0.5))
            elif dist <= inner:
                v = 1.0
            elif dist >= r:
                v = 0.0
            else:
                t = (dist - inner) / (r - inner)
                v = 0.5 * (1 + math.cos(math.pi * t))
            out[y * size + x] = int(round(v * 255))
    return Gray(size, size, out)


def encode_png(g, color=None):
    """Gray -> PNG bytes. color=None: grayscale PNG; color=(r,g,b): that colour with the gray as alpha."""
    if color is None:
        img = g.to_qimage()
    else:
        img = QImage(g.w, g.h, FMT_ARGB)
        img.fill(QColor(color[0], color[1], color[2], 255))
        a = QImage(bytes(g.data), g.w, g.h, g.w, getattr(QImage, 'Format_Alpha8', None) or QImage.Format.Format_Alpha8).copy()
        p = QPainter(img); p.setCompositionMode(COMP_DST_IN); p.drawImage(0, 0, a); p.end()
    ba = QByteArray(); buf = QBuffer(ba)
    buf.open(getattr(QIODevice, 'WriteOnly', None) or QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, 'PNG'); buf.close()
    return bytes(ba)


def from_png(data, mode='luma'):
    return to_gray(decode_image(data), mode)
