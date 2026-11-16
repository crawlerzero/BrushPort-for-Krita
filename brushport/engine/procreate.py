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

# Procreate .brushset / .brush reader -> BrushPort brush models (port of BrushPort for Photoshop's reader).
import io, math, re, zipfile, plistlib
from .model import new_brush, clamp, is_num
from .gray import from_png, invert, round_tip, trim
from .procedural import builtin_shape, builtin_grain

PX_PER_SIZE = 296.5


def num(v, d=0):
    if isinstance(v, bool):
        return 1 if v else 0
    return v if is_num(v) else d


def pct(v):
    return clamp(int(round(num(v) * 100)), 0, 100)


def spacing_to_pct(s):
    s = num(s)
    if s <= 0:
        return 1
    return clamp(int(round(math.pow(s / 0.00883, 1.25))), 1, 1000)


DUAL_MODES = {0: 'Mltp', 1: 'Mltp', 10: 'CBrn'}
TEX_MODES = {0: 'Mltp', 1: 'Mltp', 10: 'CBrn', 27: 'Hght'}
LAYER_BLEND = {0: 'Nrml', 1: 'Mltp', 2: 'Scrn', 3: 'Ovrl', 4: 'CBrn', 5: 'linearBurn', 6: 'Drkn', 7: 'Lghn', 8: 'CDdg',
               9: 'linearDodge', 10: 'Dfrn', 11: 'blendSubtraction', 14: 'SftL', 15: 'HrdL'}


def unarchive(root):
    """Resolve an NSKeyedArchiver plist into plain dicts/lists."""
    if not isinstance(root, dict) or '$objects' not in root:
        return root
    objs = root['$objects']
    memo = {}

    def res(v, depth=0):
        if isinstance(v, plistlib.UID):
            return resolve(v.data, depth)
        return v

    def resolve(i, depth):
        if i in memo:
            return memo[i]
        o = objs[i]
        if o == '$null':
            memo[i] = None; return None
        if not isinstance(o, dict):
            memo[i] = o; return o
        if depth > 60:
            return None
        out = {}
        memo[i] = out
        cls = objs[o['$class'].data] if isinstance(o.get('$class'), plistlib.UID) else None
        cname = cls.get('$classname') if isinstance(cls, dict) else None
        if cname in ('NSArray', 'NSMutableArray', 'NSSet', 'NSMutableSet'):
            arr = [res(x, depth + 1) for x in o.get('NS.objects', [])]
            memo[i] = arr; return arr
        if cname in ('NSDictionary', 'NSMutableDictionary'):
            ks = [res(x, depth + 1) for x in o.get('NS.keys', [])]
            vs = [res(x, depth + 1) for x in o.get('NS.objects', [])]
            for k, v in zip(ks, vs):
                out[k] = v
            return out
        if cname in ('NSString', 'NSMutableString'):
            memo[i] = o.get('NS.string'); return memo[i]
        if cname in ('NSData', 'NSMutableData'):
            memo[i] = o.get('NS.data'); return memo[i]
        for k, v in o.items():
            if k == '$class':
                out['$classname'] = cname; continue
            out[k] = res(v, depth + 1)
        return out

    top = root.get('$top', {})
    t = top.get('root', next(iter(top.values()), None)) if isinstance(top, dict) else None
    return res(t)


class _Files:
    def __init__(self, data):
        self.z = zipfile.ZipFile(io.BytesIO(data))
        self.names = self.z.namelist()
        self.low = {n.lower(): n for n in self.names}

    def get(self, path):
        n = self.low.get(path.lower())
        return self.z.read(n) if n else None


def _img(data, inverted):
    if not data:
        return None
    try:
        g = from_png(data, 'luma')
        return invert(g) if inverted else g
    except Exception:
        return None


def brush_from(files, d, set_name):
    arc = files.get(d + 'Brush.archive')
    if not arc:
        return None
    p = unarchive(plistlib.loads(arc))
    b = new_brush('procreate')
    nm = p.get('name')
    b['name'] = (nm.strip() if isinstance(nm, str) and nm.strip() else '') or d.rstrip('/').split('/')[-1] or 'Brush'
    b['setName'] = set_name

    tip = _img(files.get(d + 'Shape.png'), bool(p.get('shapeInverted')))
    if tip is None:
        if p.get('bundledShapePath'):
            t, label = builtin_shape(p['bundledShapePath'])
            tip = invert(t) if p.get('shapeInverted') else t
            b['notes'].append('Procreate’s built-in “%s” shape isn’t stored in the file, so a close look-alike was used.' % label)
        else:
            tip = round_tip(200, 0.92)
    tip = trim(tip)
    b['tip'] = tip
    b['tipName'] = b['name'] + ' shape'

    size = num(p.get('paintSize'), 0.1)
    b['diameter'] = min(2500, max(tip.w, tip.h)) if p.get('stamp') else clamp(int(round(size * PX_PER_SIZE)), 1, 5000)
    b['spacing'] = spacing_to_pct(p.get('plotSpacing'))
    b['angle'] = int(round(((-num(p.get('shapeAngle')) * 180) / math.pi + 540) % 360 - 180))
    b['roundness'] = clamp(int(round(num(p.get('shapeRoundness'), 1) * 100)), 1, 100)
    b['opacity'] = clamp(int(round(num(p.get('maxOpacity'), 1) * 100)), 1, 100)
    b['flow'] = clamp(int(round(num(p.get('dynamicsGlazedFlow'), 1) * 100)), 1, 100)
    b['blend'] = LAYER_BLEND.get(num(p.get('blendMode')), 'Nrml')
    stab = max(num(p.get('plotSmoothing')), num(p.get('plotMovingAverageStabilization')))
    b['smoothing'] = clamp(int(round(100 * math.pow(stab, 0.725))), 0, 100)

    sh = b['shape']
    p_size, t_size = num(p.get('dynamicsPressureSize')), num(p.get('dynamicsTiltSize'))
    if p_size > 0.001:
        sh['sizeCtrl'] = 2; sh['minDiameter'] = clamp(int(round((1 - p_size) * 100)), 0, 100)
    elif t_size > 0.001:
        sh['sizeCtrl'] = 3; sh['minDiameter'] = clamp(int(round((1 - t_size) * 100)), 0, 100)
    sh['sizeJitter'] = pct(p.get('dynamicsJitterSize'))
    sh['angleJitter'] = clamp(int(round(num(p.get('shapeScatter')) * 100)), 0, 100)
    if num(p.get('shapeRotation')) >= 0.5:
        sh['angleCtrl'] = 7
    elif p.get('shapeAzimuth') and num(p.get('shapeRotation')) > 0:
        sh['angleCtrl'] = 3
    sh['roundJitter'] = pct(p.get('jitterShapeRoundness'))
    if num(p.get('dynamicsPressureShapeRoundness'), 1) < 0.999:
        sh['roundCtrl'] = 2; sh['minRoundness'] = pct(p.get('dynamicsPressureShapeRoundnessMinimum'))
    sh['flipXJitter'] = bool(p.get('shapeFlipXJitter')); sh['flipYJitter'] = bool(p.get('shapeFlipYJitter'))
    if p.get('shapeRandomise') and not sh['angleJitter']:
        sh['angleJitter'] = 100
    sh['enabled'] = bool(sh['sizeCtrl'] or sh['sizeJitter'] or sh['angleJitter'] or sh['angleCtrl'] or sh['roundJitter']
                         or sh['roundCtrl'] or sh['flipXJitter'] or sh['flipYJitter'])

    jit, cnt = num(p.get('plotJitter')), num(p.get('shapeCount'))
    count = max(1, int(round(cnt * 16))) if cnt <= 1 else int(round(cnt))
    if jit > 0.001 or count > 1:
        b['scatter'] = {'amount': clamp(int(round(jit * 200)), 0, 1000), 'bothAxes': True, 'ctrl': 0,
                        'count': clamp(count, 1, 16), 'countJitter': pct(p.get('shapeCountJitter'))}

    grain = _img(files.get(d + 'Grain.png'), bool(p.get('textureInverted')))
    grain_note = None
    if grain is None and p.get('bundledGrainPath'):
        g, label = builtin_grain(p['bundledGrainPath'])
        if g is not None:
            grain = invert(g) if p.get('textureInverted') else g
            grain_note = 'Procreate’s built-in “%s” grain isn’t stored in the file, so a similar paper texture was used.' % label
    depth = num(p.get('grainDepth'), 1)
    if grain is not None and depth > 0.001:
        texturized = num(p.get('textureMovement'), 1) < 0.5
        b['texture'] = {
            'pattern': grain, 'name': b['name'] + ' grain',
            'scale': clamp(int(round(num(p.get('textureScale'), 1) * 35.36)), 1, 1000),
            'depth': clamp(int(round(depth * 100)), 0, 100),
            'mode': TEX_MODES.get(num(p.get('grainBlendMode')), 'Mltp'), 'invert': False,
            'brightness': clamp(int(round(num(p.get('textureBrightness')) * 255)), -150, 150),
            'contrast': clamp(int(round(num(p.get('textureContrast')) * 141.4)), -50, 100),
            'eachTip': not texturized,
            'depthJitter': pct(p.get('grainDepthJitter')), 'minDepth': pct(p.get('grainDepthMinimum')),
        }
        if grain_note:
            b['notes'].append(grain_note)

    t = b['transfer']
    p_op, t_op = num(p.get('dynamicsPressureOpacity')), num(p.get('dynamicsTiltOpacity'))
    if p_op > 0.001:
        t['opacityCtrl'] = 2; t['opacityMin'] = clamp(int(round((1 - p_op) * 100)), 0, 100)
    elif t_op > 0.001:
        t['opacityCtrl'] = 3; t['opacityMin'] = clamp(int(round((1 - t_op) * 100)), 0, 100)
    t['opacityJitter'] = pct(p.get('dynamicsJitterOpacity'))
    if num(p.get('dynamicsPressureBleed')) > 0.05:
        t['flowCtrl'] = 2; t['flowMin'] = clamp(int(round((1 - num(p.get('dynamicsPressureBleed'))) * 100)), 0, 100)
    fall = num(p.get('dynamicsFalloff'))
    if fall > 0.15 and not t['opacityCtrl']:
        t['opacityCtrl'] = 1; t['fadeSteps'] = clamp(int(round(25 + (1 - fall) * 600)), 1, 9999)
    t['enabled'] = bool(t['opacityCtrl'] or t['opacityJitter'] or t['flowCtrl'] or t['flowJitter'])

    keys = ('Hue', 'Saturation', 'Lightness', 'Darkness')
    per_tip = sum(num(p.get('dynamicsJitter' + k)) for k in keys)
    per_stroke = sum(num(p.get('dynamicsJitterStroke' + k)) for k in keys)
    if per_tip > 0.001 or per_stroke > 0.001:
        tipm = per_tip >= per_stroke
        g = lambda k: pct(p.get(('dynamicsJitter' if tipm else 'dynamicsJitterStroke') + k))
        b['color'] = {'fgbgCtrl': 0, 'fgbgJitter': pct(p.get('jitterSecondary')) if num(p.get('jitterSecondary')) > 0 else 0,
                      'hue': g('Hue'), 'sat': g('Saturation'), 'bright': max(g('Lightness'), g('Darkness')),
                      'purity': 0, 'perTip': tipm}

    b['wetEdges'] = num(p.get('wetEdgesAmount')) >= 0.5
    # Procreate wet mixing (Paint Studio "wet mix"): dilution / charge / pull
    wet = max(num(p.get('dynamicsMix')), num(p.get('dynamicsWetAccumulation')), num(p.get('paintDilution')))
    if wet > 0.05:
        b['mixing'] = {'amount': clamp(int(round(wet * 100)), 0, 100)}
    b['_raw'] = p
    return b


def attach_sub(files, parent, d):
    sub_dir = d + 'Sub01/'
    if not files.get(sub_dir + 'Brush.archive'):
        return
    sub = brush_from(files, sub_dir, parent['setName'])
    if not sub:
        return
    p = parent['_raw']
    parent['dual'] = {
        'tip': sub['tip'], 'tipName': sub['name'] + ' shape', 'diameter': sub['diameter'], 'spacing': sub['spacing'],
        'mode': DUAL_MODES.get(num(p.get('dualBlendMode')), 'Mltp'),
        'flip': bool(sub['shape']['flipXJitter'] or sub['shape']['flipYJitter']),
        'scatter': sub['scatter']['amount'] if sub['scatter'] else 0, 'bothAxes': True,
        'count': sub['scatter']['count'] if sub['scatter'] else 1,
        'roundness': sub['roundness'], 'angle': sub['angle'],
    }


def _xml_plist(s):
    out = {}
    m = re.search(r'<key>name</key>\s*<string>([^<]*)</string>', s)
    if m:
        out['name'] = m.group(1).replace('&amp;', '&').replace('&lt;', '<').replace('&gt;', '>')
    m = re.search(r'<key>brushes</key>\s*<array>([\s\S]*?)</array>', s)
    if m:
        out['brushes'] = re.findall(r'<string>([^<]*)</string>', m.group(1))
    return out


def prepare_procreate(data, file_name='Brushes'):
    files = _Files(data)
    base = re.sub(r'\.(brushset|brush)$', '', file_name, flags=re.I)
    set_name = base
    dirs = []
    pl = files.get('brushset.plist')
    if pl:
        try:
            meta = plistlib.loads(pl) if pl[:1] == b'b' else _xml_plist(pl.decode('utf-8', 'replace'))
        except Exception:
            try:
                meta = _xml_plist(pl.decode('utf-8', 'replace'))
            except Exception:
                meta = None
        if isinstance(meta, dict):
            if meta.get('name'):
                set_name = str(meta['name'])
            if isinstance(meta.get('brushes'), list):
                dirs = [str(x) + '/' for x in meta['brushes']]
    if not dirs:
        seen = []
        for n in files.names:
            m = re.match(r'^(.*/)?Brush\.archive$', n, re.I)
            if m and not re.search(r'(^|/)(Reset|Sub\d+)/', n, re.I):
                k = m.group(1) or ''
                if k not in seen:
                    seen.append(k)
        dirs = seen

    def job(d):
        def run():
            try:
                b = brush_from(files, d, set_name)
                if not b:
                    return None
                attach_sub(files, b, d)
                return b
            except Exception as e:
                return {'error': 'Could not read brush in %s: %s' % (d or file_name, e)}
        return run
    return set_name, [job(d) for d in dirs]
