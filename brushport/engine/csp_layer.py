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

# Clip Studio materials: a tar container holding a .layer (C2F) file whose SQLite pages hold 256px zlib tiles.
import re, struct, zlib
from .gray import Gray, from_png


def untar(data):
    files = {}
    p = 0
    while p + 512 <= len(data):
        hdr = data[p:p + 512]
        if hdr[0] == 0:
            break
        name = hdr[0:100].split(b'\0')[0].decode('latin1')
        prefix = hdr[345:500].split(b'\0')[0].decode('latin1')
        if prefix and hdr[257:262] == b'ustar':
            name = prefix + '/' + name
        try:
            size = int(re.sub(rb'[^0-7]', b'', hdr[124:136]) or b'0', 8)
        except ValueError:
            size = 0
        typ = hdr[156]
        p += 512
        if typ in (0, 48):
            files[name] = data[p:p + size]
        p += ((size + 511) // 512) * 512
    return files


def _enc16(s):
    return b''.join(b'\0' + c.encode('latin1') for c in s)


BEGIN = _enc16('BlockDataBeginChunk')
PARAM = _enc16('Parameter')


def varint(b, p):
    v = 0
    for i in range(8):
        c = b[p + i]
        v = v * 128 + (c & 0x7f)
        if not c & 0x80:
            return v, p + i + 1
    return v * 256 + b[p + 8], p + 9


def decode_record(payload):
    hlen, p = varint(payload, 0)
    types = []
    while p < hlen:
        t, p = varint(payload, p); types.append(t)
    vals = []
    d = hlen
    for t in types:
        if t == 0:
            vals.append(None)
        elif 1 <= t <= 6:
            n = (0, 1, 2, 3, 4, 6, 8)[t]
            vals.append(int.from_bytes(payload[d:d + n], 'big', signed=True)); d += n
        elif t == 7:
            vals.append(struct.unpack('>d', payload[d:d + 8])[0]); d += 8
        elif t == 8:
            vals.append(0)
        elif t == 9:
            vals.append(1)
        elif t >= 12 and t % 2 == 0:
            n = (t - 12) // 2; vals.append(bytes(payload[d:d + n])); d += n
        elif t >= 13:
            n = (t - 13) // 2; vals.append(bytes(payload[d:d + n]).decode('utf-8', 'replace')); d += n
        else:
            vals.append(None)
    return vals


class PageStore:
    def __init__(self, get_page, page_size, reserved=0):
        self.get_page = get_page; self.page_size = page_size; self.usable = page_size - reserved
        self.page_numbers = []

    def leaf_cells(self, n):
        pg = self.get_page(n)
        if not pg:
            return []
        ho = 100 if n == 1 else 0
        if pg[ho] != 0x0d:
            return []
        ncell = (pg[ho + 3] << 8) | pg[ho + 4]
        out = []
        for i in range(ncell):
            try:
                cp = (pg[ho + 8 + i * 2] << 8) | pg[ho + 9 + i * 2]
                if cp < 8 or cp >= self.page_size:
                    continue
                plen, p1 = varint(pg, cp)
                rowid, p2 = varint(pg, p1)
                payload = self.payload(pg, p2, plen)
                out.append({'rowid': rowid, 'payload': payload, 'complete': len(payload) == plen,
                            'overflow': plen > self.usable - 35})
            except Exception:
                pass
        return out

    def payload(self, pg, start, plen):
        U = self.usable; X = U - 35
        if plen <= X:
            return pg[start:start + plen]
        M = ((U - 12) * 32) // 255 - 23
        K = M + ((plen - M) % (U - 4))
        local = K if K <= X else M
        parts = [pg[start:start + local]]
        got = local
        nxt = struct.unpack('>I', pg[start + local:start + local + 4])[0]
        guard = 0
        while got < plen and nxt and guard < 1000000:
            guard += 1
            op = self.get_page(nxt)
            if not op:
                break
            take = min(U - 4, plen - got)
            parts.append(op[4:4 + take]); got += take
            nxt = struct.unpack('>I', op[0:4])[0]
        return b''.join(parts)


def _be32(b, o):
    return struct.unpack('>I', b[o:o + 4])[0]


def loose_pages(b):
    flags = (0x0d, 0x05, 0x0a, 0x02)
    best = None
    for ps in (512, 1024, 2048, 4096, 8192, 16384, 32768, 65536):
        if len(b) < ps * 3:
            continue
        local = None
        for a in range(ps):
            hits = tot = 0; prev = -1; votes = {}
            k = 0
            while a + k * ps + 12 < len(b):
                tot += 1
                o = a + k * ps
                ptr = _be32(b, o)
                ok = False
                if b[o] in flags and b[o + 7] < 64:
                    nc = (b[o + 3] << 8) | b[o + 4]; cs = (b[o + 5] << 8) | b[o + 6]
                    if nc < ps // 2 and (cs == 0 or (8 + nc * 2 <= cs <= ps)):
                        hits += 1; prev = -1; ok = True
                if not ok:
                    if prev >= 0 and ptr == prev + 1 and ptr < 10000000:
                        hits += 1
                        n0 = ptr - 1 - k
                        votes[n0] = votes.get(n0, 0) + 1
                    prev = ptr
                k += 1
            if tot < 3 or hits < 2:
                continue
            score = hits / tot
            if not local or score > local[2]:
                vn0, vc = 0, 0
                for n, c in votes.items():
                    if c > vc and n >= 1:
                        vc, vn0 = c, n
                local = (ps, a, score, vn0 if vc >= 2 else 0)
        if local and local[2] >= 0.4:
            best = local
            break
    if not best:
        return None
    ps, a, _, bn0 = best
    count = (len(b) - a) // ps

    def store_for(n0):
        def get(n):
            k = n - n0
            if k < 0 or k >= count:
                return None
            return b[a + k * ps:a + (k + 1) * ps]
        return PageStore(get, ps)
    tries = ([bn0] + [x for x in range(1, 17) if x != bn0]) if bn0 else list(range(1, 17))
    best_n0, best_score = (bn0 or 1), -1
    for n0 in tries:
        st = store_for(n0); score = 0
        for k in range(count):
            for c in st.leaf_cells(n0 + k):
                if c['overflow']:
                    score += 10 if c['complete'] else -10
        if score > best_score:
            best_score, best_n0 = score, n0
    st = store_for(best_n0)
    st.page_numbers = [best_n0 + k for k in range(count)]
    return st


def _c2f_chunks(b):
    if b[:4] != b'\x89C2F':
        return None
    out = []; p = 8
    while p + 8 <= len(b):
        ln = struct.unpack('<I', b[p:p + 4])[0]; typ = b[p + 4:p + 8].decode('latin1')
        out.append((typ, b[p + 8:p + 8 + ln])); p += 12 + ln
        if typ == 'TAIL':
            break
    return out


def _read_param(attr):
    i = attr.find(PARAM)
    if i < 0:
        return None
    p = i + len(PARAM)
    w, h, gw, gh = struct.unpack('>IIII', attr[p:p + 16])
    return {'w': w, 'h': h, 'gw': gw, 'gh': gh}


def _decode_blocks(blob, prm):
    w, h = prm['w'], prm['h']
    gw = prm['gw'] or -(-w // 256)
    img = bytearray(w * h)
    found = 0; channels = 0
    p = 0
    while True:
        p = blob.find(BEGIN, p)
        if p < 0:
            break
        q = p + len(BEGIN); p = q
        if q + 20 > len(blob):
            break
        index, usize, bw, bh, not_empty = struct.unpack('>IIIII', blob[q:q + 20])
        q += 20
        if not not_empty:
            continue
        zlen = struct.unpack('<I', blob[q + 4:q + 8])[0]
        try:
            raw = zlib.decompress(blob[q + 8:q + 8 + zlen])
        except Exception:
            continue
        px = bw * bh
        if not px:
            continue
        ch = max(1, int(round(len(raw) / px)))
        channels = ch
        bx = (index % gw) * bw; by = (index // gw) * bh
        cw = max(0, min(bw, w - bx))
        if ch == 1:
            plane = raw
        elif ch == 2:  # alpha plane + gray plane: alpha * darkness
            a = raw[:px]; gplane = raw[px:2 * px]
            plane = bytes((a[i] * (255 - gplane[i])) // 255 for i in range(px))
        elif ch == 5:  # alpha plane + BGRA: alpha * darkness
            a = raw[:px]; bgra = raw[px:]
            plane = bytes((a[i] * (255 - ((bgra[i * 4 + 2] * 77 + bgra[i * 4 + 1] * 150 + bgra[i * 4] * 29) >> 8))) // 255 for i in range(px))
        elif ch == 4:
            plane = raw[3::4]
        else:
            plane = raw[::ch]
        for y in range(bh):
            yy = by + y
            if yy >= h:
                break
            if cw:
                img[yy * w + bx:yy * w + bx + cw] = plane[y * bw:y * bw + cw]
        found += 1
    return Gray(w, h, img) if found else None


def decode_layer(b):
    chunks = _c2f_chunks(b)
    if chunks:
        datas = [d for t, d in chunks if t == 'dATA']
        plain = datas[1:] if len(datas) > 1 else datas
        region = b''.join(plain)
    else:
        region = b
    st = loose_pages(region)
    if not st:
        return None
    cands = []
    for n in st.page_numbers:
        for c in st.leaf_cells(n):
            try:
                v = decode_record(c['payload'])
            except Exception:
                continue
            blobs = [x for x in v if isinstance(x, bytes)]
            attr = next((x for x in blobs if PARAM in x and BEGIN not in x), None)
            data = next((x for x in blobs if BEGIN in x), None)
            if attr and data:
                cands.append((_read_param(attr), data))
            elif data:
                prm = _read_param(data)
                if prm:
                    cands.append((prm, data))
    cands.sort(key=lambda c: -(c[0]['w'] * c[0]['h'] if c[0] else 0))
    for prm, data in cands:
        if not prm or prm['w'] < 1 or prm['h'] < 1 or prm['w'] > 20000:
            continue
        img = _decode_blocks(data, prm)
        if img and any(img.data[::7]):
            return img
    return None


def decode_material(file_data):
    try:
        files = untar(file_data)
    except Exception:
        files = {}
    layer = next((k for k in files if k.lower().endswith('.layer')), None)
    thumb_k = next((k for k in files if re.search(r'thumbnail.*\.png$', k, re.I)), None)
    tip = None
    if layer:
        try:
            tip = decode_layer(files[layer])
        except Exception:
            tip = None
    thumb = None
    if thumb_k:
        try:
            thumb = from_png(files[thumb_k], 'alpha')
        except Exception:
            thumb = None
    return {'tip': tip, 'thumb': thumb, 'quality': 'full' if tip else 'thumbnail' if thumb else 'none'}


def catalog_refs(blob):
    if not isinstance(blob, (bytes, bytearray)):
        return []
    s = bytes(blob[:len(blob) // 2 * 2]).decode('utf-16-le', 'replace')
    return re.findall(r'\.:[0-9]+:[0-9]+:[0-9a-fA-F-]{20,}', s)
