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

# Clip Studio Paint .sut reader -> BrushPort brush models (port of BrushPort for Photoshop's reader).
import os, re, sqlite3, struct, tempfile
from .model import new_brush, clamp, is_num
from .gray import round_tip, trim, invert
from .csp_layer import decode_material, catalog_refs


def n(v, d=0):
    return v if is_num(v) else d


def effector(blob):
    if not isinstance(blob, (bytes, bytearray)) or len(blob) < 28:
        return None
    w = lambda i: struct.unpack('>i', blob[i * 4:i * 4 + 4])[0]
    flags = w(2) & 0xFFFFFFFF
    return {'pressure': bool(flags & 0x10), 'tilt': bool(flags & 0x20), 'velocity': bool(flags & 0x40),
            'random': bool(flags & 0x80), 'pressureMin': clamp(w(3), 0, 100), 'randomMin': clamp(w(6), -100, 100)}


TEX_MODES = {0: 'Mltp', 1: 'Drkn', 2: 'Mltp', 3: 'CBrn', 4: 'linearBurn', 5: 'blendSubtraction', 9: 'Hght', 14: 'Ovrl', 21: 'hardMix'}
DUAL_MODES = {0: 'Mltp', 1: 'Drkn', 2: 'Mltp', 3: 'CBrn', 4: 'linearBurn', 9: 'CBrn', 14: 'Ovrl', 21: 'hardMix'}
BRUSH_BLEND = {2: 'Nrml', 3: 'Drkn', 4: 'Mltp', 7: 'Scrn'}


def size_px(v, unit):
    v = n(v, 10)
    if unit == 1:
        return v * 11.811
    if unit == 2:
        return v * 4.1667
    return v


def spacing_pct(interval, auto):
    if auto == 3:
        return 4
    if auto == 2:
        return 12
    if auto == 1:
        return 30
    return clamp(int(round(n(interval, 10) / 0.856)), 1, 1000)


def _open_db(data):
    con = sqlite3.connect(':memory:')
    try:
        con.deserialize(data)
        return con, None
    except Exception:
        con.close()
    fd, path = tempfile.mkstemp(suffix='.sut')
    with os.fdopen(fd, 'wb') as f:
        f.write(data)
    return sqlite3.connect(path), path


def _rows(con, table):
    try:
        cur = con.execute('SELECT * FROM "%s"' % table)
    except sqlite3.Error:
        return []
    cols = [c[0] for c in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def prepare_csp(data, file_name='Brush'):
    if data[:16] != b'SQLite format 3\0':
        raise ValueError('Not a Clip Studio brush file')
    con, tmp = _open_db(data)
    try:
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if 'Variant' not in tables or 'Node' not in tables:
            raise ValueError('This .sut does not contain brush settings')
        variants = {v.get('VariantID'): v for v in _rows(con, 'Variant')}
        mats = {m['CatalogPath']: m for m in _rows(con, 'MaterialFile') if m.get('CatalogPath')}
        nodes = [nd for nd in _rows(con, 'Node') if nd.get('NodeVariantID') in variants or nd.get('NodeInitVariantID') in variants]
    finally:
        con.close()
        if tmp:
            try:
                os.remove(tmp)
            except OSError:
                pass
    cache = {}

    def material(ref):
        if not ref:
            return None
        if ref not in cache:
            m = mats.get(ref); r = None
            if m and m.get('FileData'):
                try:
                    r = decode_material(bytes(m['FileData']))
                except Exception:
                    r = None
            cache[ref] = r
        return cache[ref]

    def mat_image(ref, notes, what):
        r = material(ref)
        if not r:
            return None
        if r['quality'] == 'thumbnail':
            notes.append('%s recovered from the material preview (lower resolution).' % what)
        return r['tip'] or r['thumb']

    set_name = (nodes[0].get('NodeName') if len(nodes) == 1 else None) or re.sub(r'\.sut$', '', file_name, flags=re.I)

    def job(nd):
        def run():
            try:
                v = variants.get(nd.get('NodeVariantID')) or variants.get(nd.get('NodeInitVariantID'))
                return brush_from_variant(v, nd.get('NodeName') or set_name, set_name, mat_image)
            except Exception as e:
                return {'error': 'Could not read “%s”: %s' % (nd.get('NodeName'), e)}
        return run
    return set_name, [job(nd) for nd in nodes]


def brush_from_variant(v, name, set_name, mat_image):
    b = new_brush('csp')
    b['name'] = name; b['setName'] = set_name
    notes = b['notes']
    tip = None
    if n(v.get('BrushUsePatternImage')):
        refs = catalog_refs(v.get('BrushPatternImageArray'))
        uniq = list(dict.fromkeys(refs))
        tip = mat_image(uniq[0], notes, 'Brush tip') if uniq else None
        if len(uniq) > 1:
            tips = [t for t in (mat_image(r, [], 'Brush tip') for r in uniq[:16]) if t is not None]
            if len(tips) > 1:
                b['tips'] = [trim(t) for t in tips]
                notes.append('Uses %d alternating tips, kept as a Krita animated tip.' % len(tips))
        if tip is None and uniq:
            notes.append('Brush tip image could not be read, so a round tip was used.')
    if tip is None:
        tip = round_tip(200, n(v.get('BrushHardness'), 100) / 100.0)
    if n(v.get('BrushPatternReverseHorizontal')):
        b['flipX'] = True
    if n(v.get('BrushPatternReverseVertical')):
        b['flipY'] = True
    b['tip'] = trim(tip)
    b['tipName'] = name + ' tip'

    b['diameter'] = clamp(int(round(size_px(v.get('BrushSize'), n(v.get('BrushSizeUnit'))))), 1, 5000)
    b['spacing'] = spacing_pct(v.get('BrushInterval'), n(v.get('BrushAutoIntervalType')))
    b['angle'] = int(round(((-n(v.get('BrushRotation')) + 540) % 360) - 180))
    b['roundness'] = clamp(int(round(n(v.get('BrushThickness'), 100))), 1, 100)
    b['opacity'] = clamp(int(round(n(v.get('Opacity'), 100))), 1, 100)
    b['flow'] = clamp(int(round(n(v.get('BrushFlow'), 100))), 1, 100)
    b['blend'] = BRUSH_BLEND.get(n(v.get('CompositeMode'), 2), 'Nrml')
    b['smoothing'] = clamp(int(round(n(v.get('FlickerReduction')) * 2.5)), 0, 100)

    sh = b['shape']
    es = effector(v.get('BrushSizeEffector'))
    if es:
        if es['pressure']:
            sh['sizeCtrl'] = 2; sh['minDiameter'] = es['pressureMin']
        elif es['tilt']:
            sh['sizeCtrl'] = 3; sh['minDiameter'] = es['pressureMin']
        if es['random']:
            sh['sizeJitter'] = clamp(100 - es['randomMin'], 0, 100)
    rot = int(n(v.get('BrushRotationEffector')))
    if rot & 0x40:
        sh['angleCtrl'] = 7
    elif rot & 0x10:
        sh['angleCtrl'] = 2
    elif rot & 0x20:
        sh['angleCtrl'] = 3
    if rot & 0x80:
        sh['angleJitter'] = clamp(int(round(n(v.get('BrushRotationRandomScale'), 100))), 0, 100)
    et = effector(v.get('BrushThicknessEffector'))
    if et:
        if et['random']:
            sh['roundJitter'] = clamp(100 - et['randomMin'], 0, 100)
        if et['pressure']:
            sh['roundCtrl'] = 2; sh['minRoundness'] = clamp(et['pressureMin'], 1, 100)
    sh['enabled'] = bool(sh['sizeCtrl'] or sh['sizeJitter'] or sh['angleCtrl'] or sh['angleJitter'] or sh['roundJitter'] or sh['roundCtrl'])

    if n(v.get('BrushRibbon')):
        aspect = max(1, b['tip'].w / max(1, b['tip'].h))
        b['diameter'] = clamp(int(round(b['diameter'] * aspect)), 1, 5000)
        b['angle'] = 0; b['roundness'] = 100; b['spacing'] = 1000
        sh['angleCtrl'] = 6; sh['angleJitter'] = 0; sh['enabled'] = True
        notes.append('Ribbon brush: Clip Studio stretches this image along the stroke, which Krita can’t do. It’s imported as a stamp that points in the direction you drag.')

    if n(v.get('BrushUseSpray')):
        sp = size_px(v.get('BrushSpraySize'), n(v.get('BrushSpraySizeUnit')))
        amount = sp if n(v.get('BrushSpraySizeSyncBrushSize')) else sp / max(1, b['diameter']) * 100
        b['scatter'] = {'amount': clamp(int(round(amount)), 0, 1000), 'bothAxes': True, 'ctrl': 0,
                        'count': clamp(int(round(n(v.get('BrushSprayDensity'), 1))), 1, 16), 'countJitter': 0}
        if n(v.get('BrushRotationEffectorInSpray')) > 1:
            sh['angleJitter'] = max(sh['angleJitter'], clamp(n(v.get('BrushRotationRandomInSpray')), 0, 100))

    tex_ref = (catalog_refs(v.get('TextureImage')) or [None])[0]
    if tex_ref and n(v.get('TextureDensity'), 0) > 0:
        pat = mat_image(tex_ref, notes, 'Paper texture')
        if pat is not None:
            if n(v.get('TextureReverseDensity')):
                pat = invert(pat)
            b['texture'] = {
                'pattern': pat, 'name': name + ' texture',
                'scale': clamp(int(round(n(v.get('TextureScale2'), 100))), 1, 1000),
                'depth': clamp(int(round(n(v.get('TextureDensity'), 100))), 0, 100),
                'mode': TEX_MODES.get(n(v.get('TextureCompositeMode')), 'Mltp'), 'invert': False,
                'brightness': clamp(int(round(n(v.get('TextureBrightness')) * 1.2857)), -150, 150),
                'contrast': clamp(int(round(n(v.get('TextureContrast')))), -50, 100),
                'eachTip': bool(n(v.get('TextureForPlot'))), 'depthJitter': 0, 'minDepth': 0,
            }
            if n(v.get('TextureRotate')):
                notes.append('Texture rotation is not available in Krita.')

    if n(v.get('UseDualBrush')):
        dtip = None
        if n(v.get('DualUsePatternImage')):
            dtip = mat_image((catalog_refs(v.get('DualPatternImageArray')) or [None])[0], notes, 'Dual brush tip')
        if dtip is None:
            dtip = round_tip(200, n(v.get('DualHardness'), 100) / 100.0)
        dd = size_px(v.get('DualSize'), n(v.get('DualSizeUnit')))
        b['dual'] = {
            'tip': trim(dtip), 'tipName': name + ' dual tip', 'diameter': clamp(int(round(dd)), 1, 5000),
            'spacing': spacing_pct(v.get('DualInterval'), n(v.get('DualAutoIntervalType'))),
            'mode': DUAL_MODES.get(n(v.get('DualBrushCompositeMode')), 'Mltp'),
            'flip': bool(n(v.get('DualPatternReverseHorizontal')) or n(v.get('DualPatternReverseVertical'))),
            'scatter': 0, 'bothAxes': False, 'count': 1,
            'roundness': clamp(int(round(n(v.get('DualThickness'), 100))), 1, 100),
            'angle': int(round(((-n(v.get('DualRotation')) + 540) % 360) - 180)),
        }
        if n(v.get('DualUseSpray')):
            sp = size_px(v.get('DualSpraySize'), n(v.get('DualSpraySizeUnit')))
            b['dual']['scatter'] = clamp(int(round(sp if n(v.get('DualSpraySizeSyncBrushSize')) else sp / max(1, b['dual']['diameter']) * 100)), 0, 1000)
            b['dual']['count'] = clamp(int(round(n(v.get('DualSprayDensity'), 1))), 1, 16)
            b['dual']['bothAxes'] = True

    t = b['transfer']
    eo = effector(v.get('BrushOpacityEffector'))
    if eo:
        if eo['pressure']:
            t['opacityCtrl'] = 2; t['opacityMin'] = eo['pressureMin']
        elif eo['tilt']:
            t['opacityCtrl'] = 3; t['opacityMin'] = eo['pressureMin']
        if eo['random']:
            t['opacityJitter'] = clamp(100 - eo['randomMin'], 0, 100)
    ef = effector(v.get('BrushFlowEffector'))
    if ef:
        if ef['pressure']:
            t['flowCtrl'] = 2; t['flowMin'] = ef['pressureMin']
        elif ef['tilt']:
            t['flowCtrl'] = 3; t['flowMin'] = ef['pressureMin']
        if ef['random']:
            t['flowJitter'] = clamp(100 - ef['randomMin'], 0, 100)
    t['enabled'] = bool(t['opacityCtrl'] or t['opacityJitter'] or t['flowCtrl'] or t['flowJitter'])

    tip_col, stroke_col = n(v.get('BrushChangePatternColor')), n(v.get('BrushChangeStrokeColor'))
    if tip_col or stroke_col:
        pick = lambda a, s: clamp(abs(int(round(n(v.get(a)) if tip_col else n(v.get(s))))), 0, 100)
        b['color'] = {'fgbgCtrl': 0, 'fgbgJitter': pick('BrushSubColor', 'BrushStrokeSubColor'),
                      'hue': pick('BrushHueChange', 'BrushStrokeHueChange'), 'sat': pick('BrushSaturationChange', 'BrushStrokeSaturationChange'),
                      'bright': pick('BrushValueChange', 'BrushStrokeValueChange'), 'purity': 0, 'perTip': bool(tip_col)}

    b['wetEdges'] = bool(n(v.get('BrushUseWaterEdge')))
    if n(v.get('BrushUseWaterColor')) or n(v.get('BrushUseWaterColor2')):
        b['mixing'] = {'amount': clamp(int(round(n(v.get('BrushWaterColorMixRatio'), n(v.get('BrushPaintAmount'), 50)))), 0, 100)}
    return b
