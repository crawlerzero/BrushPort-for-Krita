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

# Stand-ins for Procreate's built-in shapes and grains (not stored inside brush files).
import math, re
from .gray import Gray, round_tip


def _hash(x, y, seed):
    h = (x * 374761393 + y * 668265263 + seed * 2147483647) & 0xFFFFFFFF
    h = ((h ^ (h >> 13)) * 1274126177) & 0xFFFFFFFF
    return ((h ^ (h >> 16)) & 0xFFFFFFFF) / 4294967296.0


def _fbm(x, y, period, seed, oct=5):
    v = 0.0; amp = 0.5; tot = 0.0; f = 1
    for o in range(oct):
        P = period * f; X = x * f; Y = y * f
        xi = math.floor(X); yi = math.floor(Y); tx = X - xi; ty = Y - yi
        sx = tx * tx * (3 - 2 * tx); sy = ty * ty * (3 - 2 * ty)
        m = lambda a: int(a % P)
        a = _hash(m(xi), m(yi), seed + o); b = _hash(m(xi + 1), m(yi), seed + o)
        c = _hash(m(xi), m(yi + 1), seed + o); d = _hash(m(xi + 1), m(yi + 1), seed + o)
        v += amp * (a + (b - a) * sx + (c - a) * sy + (a - b - c + d) * sx * sy)
        tot += amp; amp *= 0.5; f *= 2
    return v / tot


def _shape(size, fn):
    out = bytearray(size * size)
    for y in range(size):
        for x in range(size):
            u = (x + 0.5) / size * 2 - 1; v = (y + 0.5) / size * 2 - 1
            out[y * size + x] = max(0, min(255, int(round(fn(u, v, x, y) * 255))))
    return Gray(size, size, out)


def _rough(seed, grit):
    def fn(u, v, x, y):
        r = math.hypot(u, v)
        n = _fbm(x / 24.0, y / 24.0, 1e6, seed)
        edge = 1 - r + (n - 0.5) * 0.6
        if edge <= 0:
            return 0
        body = min(1, edge * 6)
        speck = _fbm(x / 6.0, y / 6.0, 1e6, seed + 9)
        return body * (1 if speck > grit else 0.35)
    return _shape(128, fn)


import functools


@functools.lru_cache(maxsize=32)
def builtin_shape(path):
    n = re.sub(r'\.[a-z]+$', '', str(path), flags=re.I)
    n = re.sub(r'^Brush-(Preset|Pocket|Artery|Small)-?', '', n, flags=re.I)
    k = n.lower()
    if k.startswith('soft'):
        tip = round_tip(256, 0)
    elif 'medium' in k:
        tip = round_tip(256, 0.55)
    elif 'oval' in k:
        tip = _shape(128, lambda u, v, x, y: max(0, min(1, (1 - math.hypot(u, v / 0.6)) * 40)))
    elif re.search(r'flat|marker', k):
        tip = _shape(128, lambda u, v, x, y: max(0, min(1, (1 - math.hypot(u, v / 0.35)) * 40)))
    elif 'square' in k:
        tip = _shape(128, lambda u, v, x, y: 1 if abs(u) < 0.8 and abs(v) < 0.8 else 0)
    elif re.search(r'point|^ink2?$|hard', k):
        tip = round_tip(256, 1)
    elif re.search(r'crayon|pastel|chalk|charcoal', k):
        tip = _rough(3, 0.42)
    elif re.search(r'sponge|mess|blotch|splash|bleed|flick|stamp|scribble|brick', k):
        tip = _rough(7, 0.3)
    else:
        tip = _rough(11, 0.2)
    return tip, n.replace('-', ' ')


@functools.lru_cache(maxsize=16)
def builtin_grain(path):
    n = re.sub(r'\.[a-z]+$', '', str(path), flags=re.I)
    n = re.sub(r'^Brush-(Preset|Pocket|Artery)-?', '', n, flags=re.I)
    k = n.lower()
    if 'blank' in k:
        return None, n
    S = 256
    coarse = re.search(r'corse|coarse|charcoal|mush|munched|dirty|recycled|brick', k)
    p = 8 if coarse else 16
    out = bytearray(S * S)
    for y in range(S):
        for x in range(S):
            v = _fbm(x / (S / p), y / (S / p), p, 5, 4)
            fine = _fbm(x / 4.0, y / 4.0, S / 4, 17, 2)
            v = 0.55 * v + 0.45 * fine
            if 'brick' in k:
                row = y // 16; bx = (x + (row % 2) * 16) % 32
                if y % 16 < 2 or bx < 2:
                    v *= 0.3
            out[y * S + x] = max(0, min(255, int(round((0.35 + v * 0.9) * 255))))
    return Gray(S, S, out), n.replace('-', ' ')
