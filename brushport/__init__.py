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

from krita import Krita, DockWidgetFactory, DockWidgetFactoryBase

try:
    from .ui.docker import BrushPortDocker
except Exception:
    # Something on this Krita stops BrushPort from loading. Instead of disappearing,
    # show a small panel that explains what went wrong so it can be reported.
    import traceback, sys, platform
    _err = traceback.format_exc()
    from krita import DockWidget
    try:
        from PyQt5 import QtWidgets
    except ImportError:
        from PyQt6 import QtWidgets

    class BrushPortDocker(DockWidget):
        def __init__(self):
            super().__init__()
            self.setWindowTitle('BrushPort')
            w = QtWidgets.QWidget(); v = QtWidgets.QVBoxLayout(w)
            t = QtWidgets.QLabel('<b>BrushPort couldn’t start on this Krita.</b><br><br>'
                                 'Please copy the details below and send them to '
                                 'bigdamnhero6@gmail.com or post them on the BrushPort itch.io page, '
                                 'so it can be fixed.')
            t.setWordWrap(True); v.addWidget(t)
            box = QtWidgets.QPlainTextEdit(); box.setReadOnly(True)
            box.setPlainText('Krita %s, Python %s, %s %s\n\n%s' % (
                Krita.instance().version(), sys.version.split()[0], platform.system(), platform.release(), _err))
            v.addWidget(box, 1)
            self.setWidget(w)

        def canvasChanged(self, canvas):
            pass

# Krita 5 (PyQt5) exposes the dock position unscoped as DockWidgetFactoryBase.DockRight.
# Krita 6 (PyQt6) scopes it under the DockPosition enum. Support both so the panel docks
# on either version instead of failing to load.
def _dock_right():
    try:
        return DockWidgetFactoryBase.DockRight
    except AttributeError:
        return DockWidgetFactoryBase.DockPosition.DockRight

Krita.instance().addDockWidgetFactory(
    DockWidgetFactory('brushport_docker', _dock_right(), BrushPortDocker))
