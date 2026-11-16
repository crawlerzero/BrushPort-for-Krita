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

# Loading brush files into sets of converted brushes (no UI here).
import os

EXTS = ('.abr', '.brushset', '.brush', '.sut')


def kind_of(path, head):
    ext = os.path.splitext(path)[1].lower()
    if head[:16] == b'SQLite format 3\0':
        return 'csp'
    if head[:2] == b'PK' and ext in ('.brushset', '.brush', ''):
        return 'procreate'
    if ext == '.abr' or head[:2] in (b'\x00\x01', b'\x00\x02', b'\x00\x06', b'\x00\x07', b'\x00\x09', b'\x00\x0a'):
        return 'photoshop'
    if head[:2] == b'PK':
        return 'procreate'
    return None


def prepare_file(path):
    with open(path, 'rb') as f:
        data = f.read()
    name = os.path.basename(path)
    kind = kind_of(path, data[:16])
    if kind is None:
        raise ValueError('BrushPort can’t read this kind of file.')
    try:
        if kind == 'csp':
            from .engine.csp import prepare_csp as prep
        elif kind == 'procreate':
            from .engine.procreate import prepare_procreate as prep
        else:
            from .engine.abr import prepare_abr as prep
    except ImportError as e:
        app = {'csp': 'Clip Studio', 'procreate': 'Procreate', 'photoshop': 'Photoshop'}[kind]
        raise RuntimeError('%s brushes need a part of Python this Krita doesn’t include (%s). '
                           'Please use Report a problem so it can be fixed.' % (app, getattr(e, 'name', None) or e))
    set_name, jobs = prep(data, name)
    return {'file': name, 'kind': kind, 'name': set_name, 'jobs': jobs}
