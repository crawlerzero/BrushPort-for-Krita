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

# Getting converted brushes into Krita.
# Krita's Python API can't add resources to the running session, so BrushPort writes a tagged bundle per set
# into Krita's resource folder. Krita loads the bundles when it next starts, which is why a restart is needed.
import os, re, shutil, tempfile
from .qt import QtCore, QtWidgets, Krita
from .engine.krita_writer import build_preset, build_bundle, slug

QApplication = QtWidgets.QApplication


def bundle_name(set_name, taken):
    base = 'BrushPort - %s' % slug(set_name, 60)
    name, n = base + '.bundle', 2
    while name.lower() in taken:
        name = '%s (%d).bundle' % (base, n); n += 1
    taken.add(name.lower())
    return name


def make_bundles(sets, tag_by_set, folder, progress=None, export=False):
    """sets: list of (set_name, [brush models]). Writes bundles into folder, returns their paths."""
    taken = set()
    if not export:
        try:
            taken = {f.lower() for f in os.listdir(Krita.instance().getAppDataLocation())}
        except OSError:
            pass
    taken |= {f.lower() for f in os.listdir(folder)}
    paths = []
    done = 0
    total = sum(len(b) for _, b in sets) or 1
    for set_name, brushes in sets:
        items = []
        for i, b in enumerate(brushes):
            kpp, fn, res, _ = build_preset(b, '%03d' % i)
            items.append((kpp, fn, res))
            done += 1
            if progress:
                progress(done, total)
        tag = set_name if tag_by_set else 'BrushPort'
        data = build_bundle(tag, items)
        p = os.path.join(folder, bundle_name(set_name, taken))
        with open(p, 'wb') as f:
            f.write(data)
        paths.append(p)
    return paths


def install(sets, tag_by_set, progress=None):
    """Writes a tagged bundle per set into Krita's resource folder.

    Krita only loads resource bundles at startup, so the brushes appear after the next
    restart. Returns ('restart', number of brushes). Writing files needs no Krita dialogs,
    so nothing can pop up on screen on any platform.
    """
    appdata = Krita.instance().getAppDataLocation()
    paths = make_bundles(sets, tag_by_set, appdata, progress)
    count = sum(len(b) for _, b in sets)
    return 'restart', count
