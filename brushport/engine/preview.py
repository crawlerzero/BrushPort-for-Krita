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

# Sample-stroke previews drawn with Qt (used for the docker list and the Krita preset icons).
import math, random
from .gray import Gray, resize, FMT_ARGB, QImage, QPainter, QColor

try:
    from PyQt5.QtCore import QPointF, QRectF, Qt
    from PyQt5.QtGui import QTransform
except ImportError:
    from PyQt6.QtCore import QPointF, QRectF, Qt
    from PyQt6.QtGui import QTransform

FMT_A8 = getattr(QImage, 'Format_Alpha8', None) or QImage.Format.Format_Alpha8
SRC_IN = getattr(QPainter, 'CompositionMode_SourceIn', None) or QPainter.CompositionMode.CompositionMode_SourceIn
SMOOTH_PIX = getattr(QPainter, 'SmoothPixmapTransform', None) or QPainter.RenderHint.SmoothPixmapTransform
TRANSPARENT = getattr(Qt, 'transparent', None) or Qt.GlobalColor.transparent


def _tip_image(g, color):
    a = QImage(bytes(g.data), g.w, g.h, g.w, FMT_A8).copy()
    img = QImage(g.w, g.h, FMT_ARGB); img.fill(TRANSPARENT)
    p = QPainter(img); p.drawImage(0, 0, a); p.setCompositionMode(SRC_IN); p.fillRect(img.rect(), QColor(*color)); p.end()
    return img


def stroke_preview(b, W=220, H=56, color=(38, 38, 38), background=None, shape='wave'):
    img = QImage(W, H, FMT_ARGB)
    img.fill(QColor(*background) if background else TRANSPARENT)
    tip = b['tip']
    stamp = b['spacing'] >= 300
    tmax, tmin = max(tip.w, tip.h), max(1, min(tip.w, tip.h))
    base = min(W * 0.8, H * 0.9 * (tmax / tmin)) if stamp else min(H * 0.55, 30)
    sc = min(1.0, base * 1.4 / tmax)
    small = resize(tip, max(1, tip.w * sc), max(1, tip.h * sc))
    timg = _tip_image(small, color)
    spacing_px = max(0.6, base * max(1, b['spacing']) / 100.0)
    pts = []
    x0, x1 = 14, W - 14
    prev = None; acc = 0.0
    for i in range(601):
        t = i / 600.0
        x = x0 + (x1 - x0) * t
        y = H / 2 + (math.sin(t * math.pi * 2) * H * 0.2 if shape == 'wave' else (0.5 - t) * H * 0.5)
        if prev:
            acc += math.hypot(x - prev[0], y - prev[1])
        if not prev or acc >= spacing_px:
            pts.append((x, y, t)); acc = 0.0
        prev = (x, y)
    if stamp:
        pts = [(W / 2, H / 2, 0.5)]
    sh = b.get('shape') or {}
    tr = b.get('transfer') or {}
    rnd = random.Random(7)
    op = b.get('opacity', 100) / 100.0; flow = b.get('flow', 100) / 100.0
    p = QPainter(img); p.setRenderHint(SMOOTH_PIX, True)
    for i, (x, y, t) in enumerate(pts):
        pressure = math.sin(math.pi * min(1, max(0, t)))
        size = base
        if sh.get('enabled') and sh.get('sizeCtrl') == 2:
            m = sh.get('minDiameter', 0) / 100.0; size *= m + (1 - m) * pressure
        if sh.get('enabled') and sh.get('sizeJitter'):
            size *= 1 - sh['sizeJitter'] / 100.0 * rnd.random()
        ang = -b.get('angle', 0)
        if sh.get('enabled') and sh.get('angleCtrl') == 7 and i > 0:
            px, py, _ = pts[i - 1]; ang += math.degrees(math.atan2(y - py, x - px))
        if sh.get('enabled') and sh.get('angleJitter'):
            ang += (rnd.random() - 0.5) * 360 * sh['angleJitter'] / 100.0
        a = flow * 0.9
        if tr.get('enabled') and tr.get('opacityCtrl') == 2:
            m = tr.get('opacityMin', 0) / 100.0; a *= m + (1 - m) * pressure
        sx, sy = x, y
        sct = b.get('scatter')
        if sct and sct.get('amount'):
            sx += (rnd.random() - 0.5) * size * sct['amount'] / 100.0
            sy += (rnd.random() - 0.5) * size * sct['amount'] / 100.0
        s = size / max(small.w, small.h)
        p.save()
        p.setOpacity(max(0.0, min(1.0, a * op)))
        p.translate(sx, sy); p.rotate(ang); p.scale(s, s * b.get('roundness', 100) / 100.0)
        p.drawImage(QPointF(-small.w / 2.0, -small.h / 2.0), timg)
        p.restore()
    p.end()
    return img


def png_bytes(img):
    from .gray import QByteArray, QBuffer, QIODevice
    ba = QByteArray(); buf = QBuffer(ba)
    buf.open(getattr(QIODevice, 'WriteOnly', None) or QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, 'PNG'); buf.close()
    return bytes(ba)
