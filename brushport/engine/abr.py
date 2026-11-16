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

# Photoshop .abr reader -> BrushPort brush models.
# v1/v2 (Photoshop 6 and older): tips only. v6+ (Photoshop 7 to today): 'samp' tips, 'patt' textures and
# 'desc' presets with every brush setting.
import re, struct
from .model import new_brush, clamp, is_num
from .gray import Gray, round_tip, trim


class R:
    def __init__(self, b, p=0):
        self.b = b; self.p = p

    def u8(self):
        v = self.b[self.p]; self.p += 1; return v

    def u16(self):
        v = struct.unpack_from('>H', self.b, self.p)[0]; self.p += 2; return v

    def i16(self):
        v = struct.unpack_from('>h', self.b, self.p)[0]; self.p += 2; return v

    def u32(self):
        v = struct.unpack_from('>I', self.b, self.p)[0]; self.p += 4; return v

    def i32(self):
        v = struct.unpack_from('>i', self.b, self.p)[0]; self.p += 4; return v

    def f64(self):
        v = struct.unpack_from('>d', self.b, self.p)[0]; self.p += 8; return v

    def raw(self, n):
        v = self.b[self.p:self.p + n]; self.p += n; return v

    def uni(self):
        n = self.u32()
        s = self.raw(n * 2).decode('utf-16-be', 'replace')
        return s.rstrip('\0')


# ---------------------------------------------------------------- pixels
def unpackbits_rows(r, h, w):
    lens = [r.u16() for _ in range(h)]
    out = bytearray()
    for L in lens:
        row = r.raw(L)
        line = bytearray(); i = 0
        while i < len(row):
            n = row[i]; i += 1
            if n > 128:
                cnt = 257 - n
                if i < len(row):
                    line += bytes((row[i],)) * cnt
                i += 1
            elif n < 128:
                line += row[i:i + n + 1]; i += n + 1
        if len(line) < w:
            line += bytes(w - len(line))
        out += line[:w]
    return bytes(out)


def read_plane(r, w, h, depth, compression):
    bpp = max(1, depth // 8)
    if compression:
        data = unpackbits_rows(r, h, w * bpp)
    else:
        data = r.raw(w * h * bpp)
    if bpp == 2:  # 16-bit: keep the high byte
        data = data[0::2]
    return data


# ---------------------------------------------------------------- descriptors
def _id(r):
    n = r.u32()
    return r.raw(n if n else 4).decode('latin1')


def _obj(r):
    nm = r.uni(); cls = _id(r); n = r.u32()
    d = {'$class': cls, '$name': nm}
    for _ in range(n):
        k = _id(r); d[k] = _val(r)
    return d


def _val(r):
    t = r.raw(4).decode('latin1')
    if t in ('Objc', 'GlbO'):
        return _obj(r)
    if t == 'VlLs':
        return [_val(r) for _ in range(r.u32())]
    if t == 'bool':
        return bool(r.u8())
    if t == 'long':
        return r.i32()
    if t == 'doub':
        return r.f64()
    if t == 'UntF':
        unit = r.raw(4).decode('latin1'); v = r.f64(); return v
    if t == 'TEXT':
        return r.uni()
    if t == 'enum':
        _id(r); return _id(r)
    if t == 'tdta':
        n = r.u32(); return r.raw(n)
    if t == 'obj ':  # reference: skip items
        for _ in range(r.u32()):
            k = r.raw(4).decode('latin1')
            if k == 'Enmr':
                _id(r); _id(r); _id(r)
            elif k == 'Clss':
                r.uni(); _id(r)
            elif k == 'name':
                r.uni(); _id(r); r.uni()
            else:
                break
        return None
    raise ValueError('Unknown setting type %r' % t)


# ---------------------------------------------------------------- sections
def _sections(b):
    out = {}
    p = 4
    while p + 12 <= len(b):
        sig = b[p:p + 4]; key = b[p + 4:p + 8].decode('latin1'); ln = struct.unpack_from('>I', b, p + 8)[0]
        if sig != b'8BIM':
            break
        out.setdefault(key, (p + 12, ln))
        p += 12 + ln
        if p & 1:
            p += 1
    return out


def _samples(b, start, ln, sub):
    tips = {}
    order = []
    r = R(b, start)
    end = start + ln
    while r.p + 4 < end:
        size = r.u32()
        item_end = r.p + size
        nxt = r.p + ((size + 3) & ~3)
        try:
            klen = r.u8(); uid = r.raw(klen).decode('latin1')
            if sub == 1:
                r.p += 10
            else:
                r.p += 264
            top, left, bottom, right = r.i32(), r.i32(), r.i32(), r.i32()
            depth = r.u16(); comp = r.u8()
            w, h = right - left, bottom - top
            if 0 < w < 30000 and 0 < h < 30000:
                tips[uid] = Gray(w, h, read_plane(r, w, h, depth, comp))
                order.append(uid)
        except Exception:
            pass
        r.p = nxt
        if r.p > item_end + 4 and r.p > end:
            break
    return tips, order


def _patterns(b, start, ln):
    pats = {}
    r = R(b, start); end = start + ln
    while r.p + 4 < end:
        size = r.u32(); nxt = r.p + ((size + 3) & ~3)
        try:
            ver = r.u32(); mode = r.u32(); h = r.u16(); w = r.u16()
            name = r.uni()
            klen = r.u8(); uid = r.raw(klen).decode('latin1')
            if mode == 2:
                r.p += 768 + 4  # indexed: colour table
            r.u32(); vlen = r.u32(); vend = r.p + vlen
            r.p += 16
            nch = r.u32()
            planes = []
            for c in range(nch + 2):
                if r.p + 8 > vend:
                    break
                written = r.u32()
                if not written:
                    continue
                clen = r.u32()
                if not clen:
                    continue
                cend = r.p + clen
                depth = r.u32()
                t, l, bo, ri = r.i32(), r.i32(), r.i32(), r.i32()
                d2 = r.u16(); comp = r.u8()
                pw, ph = ri - l, bo - t
                if pw > 0 and ph > 0:
                    planes.append(read_plane(r, pw, ph, d2 or depth, comp))
                r.p = cend
            if planes:
                if mode == 3 and len(planes) >= 3:
                    R_, G_, B_ = planes[0], planes[1], planes[2]
                    g = bytes((R_[i] * 77 + G_[i] * 150 + B_[i] * 29) >> 8 for i in range(w * h))
                else:
                    g = planes[0][:w * h]
                pats[uid] = (name, Gray(w, h, g))
        except Exception:
            pass
        r.p = nxt
    return pats


# ---------------------------------------------------------------- v1 / v2
def _read_v12(b, version, file_name):
    r = R(b, 2)
    count = r.u16()
    out = []
    for i in range(count):
        try:
            typ = r.u16(); size = r.u32(); nxt = r.p + size
            if typ == 1:  # computed
                r.p += 4; spacing = r.u16(); diameter = r.u16(); roundness = r.u16(); angle = r.i16(); hardness = r.u16()
                out.append({'kind': 'computed', 'name': '%s %d' % (file_name, i + 1), 'diameter': diameter,
                            'spacing': spacing, 'roundness': roundness, 'angle': angle, 'hardness': hardness})
            elif typ == 2:
                r.p += 4; spacing = r.u16()
                name = r.uni() if version == 2 else ''
                r.p += 9
                top, left, bottom, right = r.i32(), r.i32(), r.i32(), r.i32()
                depth = r.u16(); comp = r.u8()
                w, h = right - left, bottom - top
                tip = Gray(w, h, read_plane(r, w, h, depth, comp))
                out.append({'kind': 'sampled', 'name': name or '%s %d' % (file_name, i + 1), 'tip': tip, 'spacing': spacing})
            r.p = nxt
        except Exception:
            break
    return out


# ---------------------------------------------------------------- settings -> model
def _f(d, k, default=0):
    v = d.get(k, default) if isinstance(d, dict) else default
    return v if is_num(v) else (1 if v is True else 0 if v is False else default)


def _ctrl(v):
    if not isinstance(v, dict):
        return 0, 0, 0, 25
    return int(_f(v, 'bVTy')), int(round(_f(v, 'jitter'))), int(round(_f(v, 'Mnm '))), int(_f(v, 'fStp', 25))


def _brush_from_desc(p, tips, pats, set_name, idx):
    b = new_brush('photoshop')
    b['name'] = (p.get('Nm  ') or '').strip() or '%s %d' % (set_name, idx + 1)
    b['setName'] = set_name
    notes = b['notes']
    br = p.get('Brsh') if isinstance(p.get('Brsh'), dict) else {}
    cls = br.get('$class', '')
    tip = None
    if cls == 'sampledBrush' or 'sampledData' in br:
        tip = tips.get(br.get('sampledData'))
        if tip is None:
            notes.append('Its tip image isn’t inside this .abr file, so a round tip was used.')
    if tip is None:
        hard = _f(br, 'Hrdn', 100) / 100.0
        tip = round_tip(200, hard)
        b['tipName'] = 'Round %d%%' % int(round(hard * 100))
    else:
        b['tipName'] = br.get('Nm  ') or (b['name'] + ' tip')
    b['tip'] = trim(tip)
    b['diameter'] = clamp(int(round(_f(br, 'Dmtr', 30))), 1, 5000)
    b['angle'] = int(round(_f(br, 'Angl')))
    b['roundness'] = clamp(int(round(_f(br, 'Rndn', 100))), 1, 100)
    b['spacing'] = clamp(int(round(_f(br, 'Spcn', 25))), 1, 1000) if br.get('Intr', True) is not False else 1000
    b['flipX'] = bool(br.get('flipX')); b['flipY'] = bool(br.get('flipY'))

    sh = b['shape']
    if p.get('useTipDynamics'):
        sh['sizeCtrl'], sh['sizeJitter'], _, sh['fadeSteps'] = _ctrl(p.get('szVr'))
        sh['minDiameter'] = int(round(_f(p, 'minimumDiameter')))
        sh['angleCtrl'], sh['angleJitter'], _, _ = _ctrl(p.get('angleDynamics'))
        sh['roundCtrl'], sh['roundJitter'], _, _ = _ctrl(p.get('roundnessDynamics'))
        sh['minRoundness'] = int(round(_f(p, 'minimumRoundness', 25)))
        sh['flipXJitter'] = bool(p.get('flipX')); sh['flipYJitter'] = bool(p.get('flipY'))
        sh['enabled'] = True
    if p.get('useScatter'):
        ctrl, amount, _, _ = _ctrl(p.get('scatterDynamics'))
        _, cj, _, _ = _ctrl(p.get('countDynamics'))
        b['scatter'] = {'amount': clamp(amount, 0, 1000), 'bothAxes': bool(p.get('bothAxes')), 'ctrl': ctrl,
                        'count': clamp(int(round(_f(p, 'Cnt ', 1))), 1, 16), 'countJitter': cj}
    du = p.get('dualBrush')
    if isinstance(du, dict) and du.get('useDualBrush'):
        dbr = du.get('Brsh') if isinstance(du.get('Brsh'), dict) else {}
        dt = tips.get(dbr.get('sampledData')) if dbr else None
        if dt is None:
            dt = round_tip(200, _f(dbr, 'Hrdn', 100) / 100.0)
        _, dsc, _, _ = _ctrl(du.get('scatterDynamics'))
        b['dual'] = {'tip': trim(dt), 'tipName': dbr.get('Nm  ') or b['name'] + ' dual tip',
                     'diameter': clamp(int(round(_f(dbr, 'Dmtr', 30))), 1, 5000),
                     'spacing': clamp(int(round(_f(dbr, 'Spcn', 25))), 1, 1000),
                     'mode': du.get('BlnM') or 'Mltp', 'flip': bool(du.get('Flip')),
                     'scatter': dsc if du.get('useScatter') else 0, 'bothAxes': bool(du.get('bothAxes')),
                     'count': clamp(int(round(_f(du, 'Cnt ', 1))), 1, 16),
                     'roundness': clamp(int(round(_f(dbr, 'Rndn', 100))), 1, 100), 'angle': int(round(_f(dbr, 'Angl')))}
    if p.get('useTexture'):
        tx = p.get('Txtr') if isinstance(p.get('Txtr'), dict) else {}
        pat = pats.get(tx.get('Idnt'))
        if pat is None:
            notes.append('Its texture “%s” is stored in a separate Photoshop pattern file, not in this .abr, so it came in without the texture.'
                         % (tx.get('Nm  ') or 'pattern'))
        else:
            _, dj, _, _ = _ctrl(p.get('textureDepthDynamics'))
            b['texture'] = {'pattern': pat[1], 'name': pat[0] or tx.get('Nm  ') or b['name'] + ' texture',
                            'scale': clamp(int(round(_f(p, 'textureScale', 100))), 1, 1000),
                            'depth': clamp(int(round(_f(p, 'textureDepth', 100))), 0, 100),
                            'mode': p.get('textureBlendMode') or 'Mltp', 'invert': bool(p.get('InvT')),
                            'brightness': int(_f(p, 'textureBrightness')), 'contrast': int(_f(p, 'textureContrast')),
                            'eachTip': bool(p.get('TxtC')), 'depthJitter': dj,
                            'minDepth': int(round(_f(p, 'minimumDepth')))}
    t = b['transfer']
    if p.get('usePaintDynamics'):
        t['flowCtrl'], t['flowJitter'], t['flowMin'], fs = _ctrl(p.get('prVr'))
        t['opacityCtrl'], t['opacityJitter'], t['opacityMin'], fs2 = _ctrl(p.get('opVr'))
        t['fadeSteps'] = fs2 or fs
        t['enabled'] = bool(t['opacityCtrl'] or t['opacityJitter'] or t['flowCtrl'] or t['flowJitter'])
        wet = _ctrl(p.get('wtVr'))[1] + _ctrl(p.get('mxVr'))[1]
        if wet > 5:
            b['mixing'] = {'amount': clamp(wet // 2, 0, 100)}
    if p.get('useColorDynamics'):
        fc, fj, _, _ = _ctrl(p.get('clVr'))
        b['color'] = {'fgbgCtrl': fc, 'fgbgJitter': fj, 'hue': int(round(_f(p, 'H   '))), 'sat': int(round(_f(p, 'Strt'))),
                      'bright': int(round(_f(p, 'Brgh'))), 'purity': int(round(_f(p, 'purity'))),
                      'perTip': bool(p.get('colorDynamicsPerTip', True))}
    b['wetEdges'] = bool(p.get('Wtdg')); b['noise'] = bool(p.get('Nose')); b['airbrush'] = bool(p.get('Rpt '))
    to = p.get('toolOptions') if isinstance(p.get('toolOptions'), dict) else None
    if to:
        b['opacity'] = clamp(int(_f(to, 'Opct', 100)), 1, 100)
        b['flow'] = clamp(int(_f(to, 'flow', 100)), 1, 100)
        b['blend'] = to.get('Md  ') or 'Nrml'
        b['smoothing'] = clamp(int(round(_f(to, 'smoothingValue', 10))), 0, 100) if to.get('smoothing') else 0
    if b['noise']:
        notes.append('Photoshop’s Noise option has no Krita equivalent, so it was left out.')
    if b['airbrush']:
        b['info'].append('Airbrush build-up came across as Krita’s airbrush option.')
    return b


def prepare_abr(data, file_name='Brushes'):
    if len(data) < 4:
        raise ValueError('Empty file')
    set_name = re.sub(r'\.abr$', '', file_name, flags=re.I)
    version, sub = struct.unpack_from('>HH', data, 0)
    if version in (1, 2):
        items = _read_v12(data, version, set_name)

        def job12(it):
            def run():
                b = new_brush('photoshop'); b['name'] = it['name']; b['setName'] = set_name
                if it['kind'] == 'computed':
                    b['tip'] = round_tip(200, it['hardness'] / 100.0); b['diameter'] = clamp(it['diameter'], 1, 5000)
                    b['roundness'] = clamp(it['roundness'], 1, 100); b['angle'] = it['angle']
                else:
                    b['tip'] = trim(it['tip']); b['diameter'] = clamp(max(it['tip'].w, it['tip'].h), 1, 5000)
                b['spacing'] = clamp(it['spacing'] or 25, 1, 1000)
                b['tipName'] = b['name'] + ' tip'
                b['notes'].append('Old Photoshop brush file (before Photoshop 7): only the tip shape and spacing are stored.')
                return b
            return run
        return set_name, [job12(it) for it in items]
    if version < 6 or version > 12:
        raise ValueError('Unsupported .abr version %d' % version)
    secs = _sections(data)
    tips, order = _samples(data, *secs['samp'], sub) if 'samp' in secs else ({}, [])
    pats = _patterns(data, *secs['patt']) if 'patt' in secs else {}
    presets = []
    if 'desc' in secs:
        try:
            r = R(data, secs['desc'][0]); r.u32()
            root = _obj(r)
            presets = [x for x in (root.get('Brsh') or []) if isinstance(x, dict)]
        except Exception:
            presets = []

    if presets:
        def job(i, pr):
            def run():
                try:
                    return _brush_from_desc(pr, tips, pats, set_name, i)
                except Exception as e:
                    return {'error': 'Could not read brush %d: %s' % (i + 1, e)}
            return run
        return set_name, [job(i, pr) for i, pr in enumerate(presets)]

    # tips without presets: one plain brush per tip
    def tjob(i, uid):
        def run():
            b = new_brush('photoshop'); b['name'] = '%s %d' % (set_name, i + 1); b['setName'] = set_name
            b['tip'] = trim(tips[uid]); b['diameter'] = clamp(max(b['tip'].w, b['tip'].h), 1, 5000); b['spacing'] = 25
            b['tipName'] = b['name'] + ' tip'
            b['notes'].append('This .abr only holds tip shapes, so default settings were used.')
            return b
        return run
    return set_name, [tjob(i, u) for i, u in enumerate(order)]
