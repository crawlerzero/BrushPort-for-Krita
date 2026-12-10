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

# BrushPort brush models -> Krita 5 pixel-brush presets (.kpp, version 5.0 with tips/textures embedded)
# and Krita resource bundles (.bundle) tagged with the set name.
import base64, hashlib, io, math, re, struct, zipfile, zlib, datetime
from xml.sax.saxutils import escape, quoteattr
from .krita_base import BASE
from .gray import Gray, resize, invert, encode_png, FMT_GRAY, QImage
from .preview import stroke_preview, png_bytes

COMPOSITE = {'Nrml': 'normal', 'Mltp': 'multiply', 'Scrn': 'screen', 'Ovrl': 'overlay', 'CBrn': 'burn',
             'linearBurn': 'linear_burn', 'Drkn': 'darken', 'Lghn': 'lighten', 'CDdg': 'dodge',
             'linearDodge': 'linear_dodge', 'Dfrn': 'diff', 'blendSubtraction': 'subtract', 'SftL': 'soft_light',
             'HrdL': 'hard_light'}
MASKING = {'Mltp': 'multiply', 'Drkn': 'darken', 'Ovrl': 'overlay', 'CBrn': 'burn', 'linearBurn': 'burn',
           'CDdg': 'dodge', 'linearDodge': 'dodge', 'blendSubtraction': 'subtract'}
TEXMODE = {'Mltp': 0, 'blendSubtraction': 1, 'Drkn': 4, 'Ovrl': 5, 'CDdg': 6, 'CBrn': 7, 'linearDodge': 8,
           'linearBurn': 9, 'hardMix': 10, 'Hght': 14, 'linearHeight': 15}


def slug(s, n=40):
    # '&' is stripped too: Krita silently skips bundle resources whose zip
    # entry path contains '&' (verified 5.3.5: 10 presets dropped)
    s = re.sub(r'[\\/:*?"<>|&\x00-\x1f]+', ' ', str(s)).strip()
    s = re.sub(r'\s+', ' ', s)
    return (s[:n].strip() or 'Brush')


def _f(v):
    s = ('%.6f' % v).rstrip('0').rstrip('.')
    return s if s not in ('-0', '') else '0'


def curve(*pts):
    return ''.join('%s,%s;' % (_f(x), _f(y)) for x, y in pts)


def sensors_xml(sensors):
    """sensors: list of (id, curve or None, attrs dict)."""
    def one(tag, sid, cv, attrs):
        a = ''.join(' %s="%s"' % (k, v) for k, v in attrs.items())
        if cv:
            return '<%s id="%s"%s> <curve>%s</curve> </%s>' % (tag, sid, a, cv, tag)
        return '<%s id="%s"%s/>' % (tag, sid, a)
    if not sensors:
        return '<!DOCTYPE params> <params id="pressure"/> '
    if len(sensors) == 1:
        sid, cv, attrs = sensors[0]
        return '<!DOCTYPE params> ' + one('params', sid, cv, attrs) + ' '
    inner = ' '.join(one('ChildSensor', sid, cv, attrs) for sid, cv, attrs in sensors)
    return '<!DOCTYPE params> <params id="sensorslist"> ' + inner + ' </params> '


def set_option(P, name, value=1.0, sensors=None, enabled=None, mode=0, prefix=''):
    if enabled is not None:
        P[prefix + 'Pressure' + name] = 'true' if enabled else 'false'
    P[prefix + name + 'Value'] = _f(value)
    P[prefix + name + 'UseCurve'] = 'true' if sensors else 'false'
    P[prefix + name + 'UseSameCurve'] = 'false' if sensors else 'true'
    P[prefix + name + 'Sensor'] = sensors_xml(sensors or [])
    P[prefix + name + 'curveMode'] = str(mode)
    if sensors:
        P[prefix + name + 'commonCurve'] = '0,0;1,1;'


def control_sensor(ctrl, minimum, fade_steps=25, rising=True):
    """Photoshop control (2 pressure, 3 tilt, 1 fade, 4 wheel, 5 rotation) -> Krita sensor."""
    m = max(0.0, min(1.0, minimum / 100.0))
    if ctrl == 2:
        return ('pressure', curve((0, m), (1, 1)), {})
    if ctrl == 3:
        return ('declination', curve((0, 1), (1, m)), {})
    if ctrl == 1:
        return ('fade', curve((0, 1), (1, m)), {'length': str(max(1, int(fade_steps))), 'periodic': '0'})
    if ctrl == 4:
        return ('tangentialpressure', curve((0, m), (1, 1)), {})
    if ctrl == 5:
        return ('rotation', curve((0, m), (1, 1)), {})
    return None


def jitter_sensor(j, stroke=False):
    j = max(0.0, min(1.0, j / 100.0))
    return ('fuzzystroke' if stroke else 'fuzzy', curve((0, 1 - j), (1, 1)), {})


def _tip_png(g, flip_x=False, flip_y=False, roundness=100):
    img = g.to_qimage()
    if flip_x or flip_y:
        img = img.mirrored(bool(flip_x), bool(flip_y))
        g = Gray.from_qimage(img)
    if roundness < 100:
        g = resize(g, g.w, max(1, g.h * roundness / 100.0))
    return encode_png(invert(g)), g  # Krita tips: dark ink on white


def _brush_def(filename, spacing_pct, scale, angle_deg):
    return ('<Brush type="png_brush" filename=%s spacing="%s" useAutoSpacing="0" autoSpacingCoeff="1" '
            'scale="%s" angle="%s" BrushVersion="2" ColorAsMask="0" preserveLightness="0" brushApplication="0" '
            'AdjustmentMidPoint="127" BrightnessAdjustment="0" ContrastAdjustment="0" AutoAdjustMidPoint="0" '
            'AdjustmentVersion="2"/> ') % (quoteattr(filename), _f(max(0.01, spacing_pct / 100.0)), _f(scale),
                                           _f(math.radians(angle_deg)))


def _res_name(label, data):
    # Krita lists tips and textures by file name, so keep it readable; the short code keeps it unique
    return '%s (BP %s).png' % (slug(label, 48), hashlib.md5(data).hexdigest()[:6])


class Resource:
    def __init__(self, rtype, filename, name, data):
        self.type, self.filename, self.name, self.data = rtype, filename, name, data
        self.md5 = hashlib.md5(data).hexdigest()


def build_preset(b, uid, embed=False):
    """Returns (kpp bytes, preset file name, [Resource], notes)."""
    notes = []
    P = dict(BASE)
    base = 'BrushPort_%s_%s' % (slug(b['setName'] or 'Set', 24).replace(' ', '_'), uid)
    resources = []

    # ---- tip
    tip_bytes, tip_g = _tip_png(b['tip'], b.get('flipX'), b.get('flipY'), b.get('roundness', 100))
    tip_res = Resource('brushes', _res_name(b.get('tipName') or b['name'], tip_bytes), slug(b.get('tipName') or b['name'], 60), tip_bytes)
    resources.append(tip_res)
    spacing = b['spacing']
    sc = b.get('scatter')
    if sc and sc.get('count', 1) > 1:
        spacing = max(1, spacing / sc['count'])
        notes.append('Krita paints one tip per step, so its %d tips per step became tighter spacing.' % sc['count'])
    scale = b['diameter'] / float(max(tip_g.w, tip_g.h, 1))
    P['brush_definition'] = _brush_def(tip_res.filename, spacing, scale, b.get('angle', 0))
    P['requiredBrushFile'] = tip_res.filename
    P['requiredBrushFilesList'] = tip_res.filename

    # ---- size
    sh = b['shape']
    s_sensors = []
    if sh.get('enabled'):
        cs = control_sensor(sh.get('sizeCtrl', 0), sh.get('minDiameter', 0), sh.get('fadeSteps', 25))
        if cs:
            s_sensors.append(cs)
        if sh.get('sizeJitter'):
            s_sensors.append(jitter_sensor(sh['sizeJitter']))
    set_option(P, 'Size', 1.0, s_sensors, enabled=bool(s_sensors))

    # ---- rotation
    r_sensors = []
    if sh.get('enabled'):
        ac = sh.get('angleCtrl', 0)
        if ac in (6, 7):
            r_sensors.append(('drawingangle', curve((0, 0), (1, 1)),
                              {'angleOffset': '0', 'fanCornersEnabled': '0', 'fanCornersStep': '30',
                               'lockedAngleMode': '1' if ac == 6 else '0'}))
        elif ac == 3:
            r_sensors.append(('ascension', curve((0, 0), (1, 1)), {}))
        elif ac == 2:
            r_sensors.append(('pressure', curve((0, 0), (1, 1)), {}))
        elif ac == 5:
            r_sensors.append(('rotation', curve((0, 0), (1, 1)), {}))
        if sh.get('angleJitter'):
            j = sh['angleJitter'] / 100.0
            r_sensors.append(('fuzzy', curve((0, 0.5 - j / 2), (1, 0.5 + j / 2)), {}))
        if sh.get('roundJitter') or sh.get('roundCtrl'):
            notes.append('Roundness dynamics have no direct Krita match, so the tip keeps its set roundness.')
    set_option(P, 'Rotation', 1.0, r_sensors, enabled=bool(r_sensors), mode=1 if len(r_sensors) > 1 else 0)

    # ---- mirror (flip jitter)
    if sh.get('flipXJitter') or sh.get('flipYJitter'):
        set_option(P, 'Mirror', 1.0, [('fuzzy', None, {})], enabled=True)
        P['HorizontalMirrorEnabled'] = 'true' if sh.get('flipXJitter') else 'false'
        P['VerticalMirrorEnabled'] = 'true' if sh.get('flipYJitter') else 'false'

    # ---- scatter
    if sc and sc.get('amount'):
        sensors = []
        cs = control_sensor(sc.get('ctrl', 0), 0)
        if cs:
            sensors.append(cs)
        set_option(P, 'Scatter', sc['amount'] / 100.0, sensors, enabled=True)
        P['Scattering/AxisX'] = 'true' if sc.get('bothAxes') else 'false'
        P['Scattering/AxisY'] = 'true'

    # ---- opacity / flow
    tr = b['transfer']
    o_sensors, f_sensors = [], []
    if tr.get('enabled'):
        cs = control_sensor(tr.get('opacityCtrl', 0), tr.get('opacityMin', 0), tr.get('fadeSteps', 25))
        if cs:
            o_sensors.append(cs)
        if tr.get('opacityJitter'):
            o_sensors.append(jitter_sensor(tr['opacityJitter']))
        cs = control_sensor(tr.get('flowCtrl', 0), tr.get('flowMin', 0), tr.get('fadeSteps', 25))
        if cs:
            f_sensors.append(cs)
        if tr.get('flowJitter'):
            f_sensors.append(jitter_sensor(tr['flowJitter']))
    set_option(P, 'Opacity', b.get('opacity', 100) / 100.0, o_sensors)
    set_option(P, 'Flow', b.get('flow', 100) / 100.0, f_sensors)

    # ---- colour dynamics
    c = b.get('color')
    if c:
        stroke = not c.get('perTip', True)
        for key, val in (('h', c.get('hue', 0)), ('s', c.get('sat', 0)), ('v', c.get('bright', 0))):
            if val:
                set_option(P, key, val / 100.0, [('fuzzystroke' if stroke else 'fuzzy', None, {})], enabled=True)
        if c.get('fgbgJitter'):
            set_option(P, 'Mix', c['fgbgJitter'] / 100.0, [('fuzzystroke' if stroke else 'fuzzy', None, {})], enabled=True)

    # ---- texture
    tx = b.get('texture')
    if tx and tx.get('pattern') is not None:
        pat_bytes = encode_png(tx['pattern'])
        pres = Resource('patterns', _res_name(tx.get('name') or b['name'] + ' texture', pat_bytes), slug(tx.get('name') or b['name'] + ' texture', 60), pat_bytes)
        resources.append(pres)
        P['Texture/Pattern/Enabled'] = 'true'
        P['Texture/Pattern/PatternMD5'] = base64.b64encode(hashlib.md5(pat_bytes).digest()).decode()
        P['Texture/Pattern/PatternMD5Sum'] = pres.md5
        P['Texture/Pattern/PatternFileName'] = pres.filename
        P['Texture/Pattern/Name'] = pres.name
        P['Texture/Pattern/Scale'] = _f(max(0.01, tx.get('scale', 100) / 100.0))
        P['Texture/Pattern/Brightness'] = _f(max(-1.0, min(1.0, tx.get('brightness', 0) / 150.0)))
        P['Texture/Pattern/Contrast'] = _f(max(0.0, 1.0 + tx.get('contrast', 0) / 100.0))
        P['Texture/Pattern/NeutralPoint'] = '0.5'
        P['Texture/Pattern/OffsetX'] = '0'; P['Texture/Pattern/OffsetY'] = '0'
        P['Texture/Pattern/isRandomOffsetX'] = 'false'; P['Texture/Pattern/isRandomOffsetY'] = 'false'
        P['Texture/Pattern/TexturingMode'] = str(TEXMODE.get(tx.get('mode'), 0))
        P['Texture/Pattern/UseSoftTexturing'] = 'false'
        P['Texture/Pattern/CutoffLeft'] = '0'; P['Texture/Pattern/CutoffRight'] = '255'; P['Texture/Pattern/CutoffPolicy'] = '0'
        P['Texture/Pattern/Invert'] = 'true' if tx.get('invert') else 'false'
        P['Texture/Pattern/AutoInvertOnErase'] = 'false'
        depth = tx.get('depth', 100) / 100.0
        t_sensors = []
        if tx.get('depthJitter'):
            t_sensors.append(jitter_sensor(tx['depthJitter']))
        set_option(P, 'Texture/Strength/', depth, t_sensors, enabled=True)
        P['Texture/Strength/StrengthVersion'] = '2'

    # ---- dual brush -> Krita masked brush
    du = b.get('dual')
    if du and du.get('tip') is not None:
        dbytes, dg = _tip_png(du['tip'], du.get('flip'), False, du.get('roundness', 100))
        dres = Resource('brushes', _res_name(du.get('tipName') or b['name'] + ' dual tip', dbytes), slug(du.get('tipName') or b['name'] + ' dual tip', 60), dbytes)
        resources.append(dres)
        mp = 'MaskingBrush/Preset/'
        P['MaskingBrush/Enabled'] = 'true'
        P['MaskingBrush/MaskingCompositeOp'] = MASKING.get(du.get('mode'), 'multiply')
        P['MaskingBrush/UseMasterSize'] = 'true'
        P['MaskingBrush/MasterSizeCoeff'] = _f(max(0.01, du['diameter'] / float(max(1, b['diameter']))))
        dscale = du['diameter'] / float(max(dg.w, dg.h, 1))
        dsp = du['spacing'] / max(1, du.get('count', 1))
        P[mp + 'brush_definition'] = _brush_def(dres.filename, dsp, dscale, du.get('angle', 0))
        P[mp + 'requiredBrushFile'] = dres.filename
        P[mp + 'requiredBrushFilesList'] = dres.filename
        if du.get('scatter'):
            set_option(P, 'Scatter', du['scatter'] / 100.0, None, enabled=True, prefix=mp)
            P[mp + 'Scattering/AxisX'] = 'true' if du.get('bothAxes') else 'false'
            P[mp + 'Scattering/AxisY'] = 'true'
        P['requiredBrushFilesList'] = tip_res.filename + ';' + dres.filename
        if du.get('mode') not in MASKING:
            notes.append('Its dual brush blend mode has no exact Krita match, so Multiply was used.')

    # ---- other options
    P['CompositeOp'] = COMPOSITE.get(b.get('blend'), 'normal')
    if b.get('airbrush'):
        P['PaintOpSettings/isAirbrushing'] = 'true'; P['PaintOpSettings/rate'] = '20'
    if b.get('wetEdges'):
        notes.append('Wet edges have no Krita equivalent in this brush type, so they were left out.')
    if b.get('mixing'):
        notes.append('This brush blends wet paint. It comes in as a regular brush; Krita’s Color Smudge brushes can recreate the mixing.')

    # ---- XML
    name = b['name']
    res_xml = ''.join('<resource type=%s md5sum=%s name=%s filename=%s><![CDATA[%s]]></resource>' % (
        quoteattr(r.type), quoteattr(r.md5), quoteattr(r.name), quoteattr(r.filename),
        base64.b64encode(r.data).decode()) for r in resources)
    params = ''.join('<param type="string" name=%s><![CDATA[%s]]></param>' % (quoteattr(k), v.replace(']]>', ']]]]><![CDATA[>'))
                     for k, v in sorted(P.items()))
    # Inside a bundle the tips and textures travel as bundle files; a standalone preset carries them inside.
    if embed:
        xml = '<Preset paintopid="paintbrush" name=%s embedded_resources="%d"><resources>%s</resources>%s</Preset>' % (
            quoteattr(name), len(resources), res_xml, params)
    else:
        xml = '<Preset paintopid="paintbrush" name=%s embedded_resources="0">%s</Preset>' % (quoteattr(name), params)

    # ---- preset icon: 200x200 PNG with the preset in a text chunk
    icon = stroke_preview(b, 200, 200, color=(30, 30, 30), background=(245, 245, 245), shape='diag')
    png = png_bytes(icon)
    kpp = _png_with_text(png, [('version', '5.0', False), ('preset', xml, True)])
    return kpp, base + '.kpp', resources, notes


def _chunk(typ, data):
    c = struct.pack('>I', len(data)) + typ + data
    return c + struct.pack('>I', zlib.crc32(typ + data) & 0xffffffff)


def _png_with_text(png, texts):
    # insert tEXt / zTXt chunks after IHDR
    ihdr_end = 8 + 12 + struct.unpack('>I', png[8:12])[0]
    extra = b''
    for key, val, compress in texts:
        if compress:
            # iTXt keeps UTF-8 names intact (Qt reads tEXt, zTXt and iTXt)
            extra += _chunk(b'iTXt', key.encode('latin1') + b'\0\x01\x00\0\0' + zlib.compress(val.encode('utf-8')))
        else:
            extra += _chunk(b'tEXt', key.encode('latin1') + b'\0' + val.encode('latin1'))
    return png[:ihdr_end] + extra + png[ihdr_end:]


def build_bundle(set_name, items, author='BrushPort'):
    """items: list of (kpp bytes, kpp filename, resources[, extra tags]).
    Returns .bundle bytes. Every preset is tagged with the set name and
    'BrushPort'; extra per-preset tags (e.g. category paths like
    'Walls/Wall_Stone') are added after them. Krita indexes manifest tags
    into its resource cache and offers them as filter groups in the brush
    preset docker."""
    buf = io.BytesIO()
    z = zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED)
    z.writestr(zipfile.ZipInfo('mimetype'), 'application/x-krita-resourcebundle', compress_type=zipfile.ZIP_STORED)
    entries = []
    seen = set()
    tag = escape(set_name)
    for item in items:
        kpp, fname, resources = item[0], item[1], item[2]
        extra_tags = item[3] if len(item) > 3 else []
        for r in resources:
            folder = 'brushes' if r.type == 'brushes' else 'patterns'
            path = '%s/%s' % (folder, r.filename)
            if path in seen:
                continue
            seen.add(path)
            z.writestr(path, r.data)
            entries.append(' <manifest:file-entry manifest:media-type="%s" manifest:full-path=%s manifest:md5sum="%s"/>'
                           % (r.type, quoteattr(path), r.md5))
        path = 'paintoppresets/' + fname
        z.writestr(path, kpp)
        tags = ''.join('<manifest:tag>%s</manifest:tag>' % escape(t)
                       for t in [set_name, 'BrushPort'] + list(extra_tags))
        entries.append((' <manifest:file-entry manifest:media-type="paintoppresets" manifest:full-path=%s manifest:md5sum="%s">\n'
                        '  <manifest:tags>\n   %s\n  </manifest:tags>\n'
                        ' </manifest:file-entry>') % (quoteattr(path), hashlib.md5(kpp).hexdigest(), tags))
    manifest = ('<?xml version="1.0" encoding="UTF-8"?>\n<manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" manifest:version="1.2">\n'
                ' <manifest:file-entry manifest:media-type="application/x-krita-resourcebundle" manifest:full-path="/"/>\n'
                + '\n'.join(entries) + '\n</manifest:manifest>\n')
    z.writestr('META-INF/manifest.xml', manifest)
    today = datetime.date.today().strftime('%d/%m/%Y')
    meta = ('<?xml version="1.0" encoding="UTF-8"?>\n<meta:meta>\n <meta:generator>BrushPort for Krita</meta:generator>\n'
            ' <meta:bundle-version>1</meta:bundle-version>\n <dc:author>%s</dc:author>\n <dc:title>%s</dc:title>\n'
            ' <dc:description>Converted with BrushPort for Krita.</dc:description>\n <meta:initial-creator>%s</meta:initial-creator>\n'
            ' <cd:creator>%s</cd:creator>\n <meta:creation-date>%s</meta:creation-date>\n <meta:dc-date>%s</meta:dc-date>\n'
            ' <meta:email></meta:email>\n <meta:license></meta:license>\n <meta:website></meta:website>\n</meta:meta>\n') % (
        escape(author), tag, escape(author), escape(author), today, today)
    z.writestr('meta.xml', meta)
    if items:
        z.writestr('preview.png', _bundle_preview(items))
    z.close()
    return buf.getvalue()


def _bundle_preview(items):
    # first preset icon doubles as the bundle preview
    png = items[0][0]
    img = QImage.fromData(png)
    return png_bytes(img.scaled(256, 256))
