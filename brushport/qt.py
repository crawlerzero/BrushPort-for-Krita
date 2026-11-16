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

# One import point for Qt so BrushPort runs in Krita 5 (PyQt5) and Krita 6 (PyQt6).
try:
    from PyQt5 import QtCore, QtGui, QtWidgets
    QT6 = False
except ImportError:
    from PyQt6 import QtCore, QtGui, QtWidgets
    QT6 = True
from krita import Krita, DockWidget, DockWidgetFactory, DockWidgetFactoryBase  # noqa: F401

Qt = QtCore.Qt


def enum(owner, name):
    """Qt5 flat enums vs Qt6 scoped enums: enum(Qt, 'AlignCenter')."""
    v = getattr(owner, name, None)
    if v is not None:
        return v
    for scope in dir(owner):
        s = getattr(owner, scope, None)
        if s is not None and hasattr(s, name) and isinstance(s, type):
            return getattr(s, name)
    raise AttributeError(name)
