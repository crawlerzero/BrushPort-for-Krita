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

VERSION = '1.1'
CHANGELOG = [
    ('1.1', '17 Nov 2026', [
        'BrushPort for Krita is now free and open source under the GNU GPL v3',
        'The full source code is now included in the download, readable and free to study, modify and share',
        'No change to how the plugin works — same import, same brushes',
    ]),
    ('1.0.4', '17 Nov 2026', [
        'Fixed BrushPort not starting on Krita 6',
    ]),
    ('1.0.3', '17 Nov 2026', [
        'Fixed BrushPort not starting on Linux',
        'Importing no longer opens any extra windows on Linux',
        'After importing, BrushPort now asks you to restart Krita once so the new brushes show up',
        'Fewer brushes show a warning mark: only ones that actually lost something are flagged',
    ]),
    ('1.0.2', '16 Nov 2026', [
        'BrushPort now starts on more Krita setups, including ones missing some optional parts of Python',
        'If something still stops BrushPort from starting, its panel now explains why instead of the plugin being greyed out',
    ]),
    ('1.0.1', '16 Nov 2026', [
        'Added a step-by-step PDF guide with pictures, for both Krita and Photoshop',
    ]),
    ('1.0', '16 Nov 2026', [
        'First public release of BrushPort for Krita',
        'Works on Windows. Mac and Linux are in beta',
    ]),
    ('0.2 Insider', '16 Nov 2026', [
        'Small text is now easy to read on Krita’s dark theme',
        'Tidier menu button',
        '“Save as Krita bundle” is now “Export as Krita bundle”',
        'About and What carries over explain how BrushPort goes further than Krita’s own .abr import',
    ]),
    ('0.1 Insider', '14 Nov 2026', [
        'First build of BrushPort for Krita',
        'Imports Photoshop (.abr), Procreate (.brushset, .brush) and Clip Studio Paint (.sut) brushes',
        'Adds them to Krita’s brush presets, tagged with their set name',
        'Save as a Krita bundle to keep or move brushes',
    ]),
    ('Early tests', '14 Nov 2026', [
        'Checked what Krita’s Python plugins can do on a real PC with a small probe',
        'Studied real Krita brush packs to match how Krita brushes are built',
        'First test bundles converted from Photoshop, Procreate and Clip Studio brushes and painted with in Krita 5.3',
    ]),
]
