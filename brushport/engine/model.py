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

# Neutral brush model shared by every reader and writer (same fields as BrushPort for Photoshop).
# Control ids (Photoshop numbering): 0 Off, 1 Fade, 2 Pen Pressure, 3 Pen Tilt, 4 Stylus Wheel, 5 Rotation,
# 6 Initial Direction, 7 Direction


def clamp(v, a, b):
    return a if v < a else b if v > b else v


def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and v not in (float('inf'), float('-inf'))


def new_brush(source):
    return {
        'source': source, 'name': 'Brush', 'setName': '', 'notes': [], 'info': [],
        'tip': None, 'tipName': 'tip', 'tips': None,
        'diameter': 30, 'angle': 0, 'roundness': 100, 'spacing': 10, 'flipX': False, 'flipY': False,
        'shape': {
            'enabled': False, 'sizeCtrl': 0, 'sizeJitter': 0, 'minDiameter': 0, 'fadeSteps': 25,
            'angleCtrl': 0, 'angleJitter': 0, 'roundCtrl': 0, 'roundJitter': 0, 'minRoundness': 25,
            'flipXJitter': False, 'flipYJitter': False,
        },
        'scatter': None,  # {amount, bothAxes, ctrl, count, countJitter}
        'texture': None,  # {pattern, name, scale, depth, mode, invert, brightness, contrast, eachTip, depthJitter, minDepth}
        'dual': None,     # {tip, tipName, diameter, spacing, mode, flip, scatter, bothAxes, count, roundness, angle}
        'transfer': {'enabled': False, 'opacityCtrl': 0, 'opacityJitter': 0, 'opacityMin': 0,
                     'flowCtrl': 0, 'flowJitter': 0, 'flowMin': 0, 'fadeSteps': 25},
        'color': None,    # {fgbgCtrl, fgbgJitter, hue, sat, bright, purity, perTip}
        'wetEdges': False, 'noise': False, 'airbrush': False,
        'opacity': 100, 'flow': 100, 'blend': 'Nrml', 'smoothing': 10,
        'mixing': None,   # {amount} colour mixing (smudge) when the source brush blends paint
    }
