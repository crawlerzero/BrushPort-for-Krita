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

# The BrushPort docker (Settings > Dockers > BrushPort).
import base64, json, os, platform, re, sys, threading, traceback
from ..qt import QtCore, QtGui, QtWidgets, Qt, Krita, DockWidget, enum
from ..version import VERSION, CHANGELOG
from ..library import prepare_file, EXTS
from .. import installer
from ..engine.preview import stroke_preview
from .icons import ICONS

W = QtWidgets
FORM_KEY = 'ec48d8a0-1db1-45b9-80f1-0d98862b0e13'
FORM_URL = 'https://api.web3forms.com/submit'
CONTACT = 'bigdamnhero6@gmail.com'
MIN_WORDS, MAX_WORDS = 20, 200
DIM = '#b9bec3'  # quiet but readable on Krita's dark theme
ROLE = enum(Qt, 'UserRole')
CHECKED, UNCHECKED = enum(Qt, 'Checked'), enum(Qt, 'Unchecked')
JUSTIFY = enum(Qt, 'AlignJustify')


def pix(name, size):
    p = QtGui.QPixmap()
    p.loadFromData(base64.b64decode(ICONS[name]))
    return p.scaled(size, size, enum(Qt, 'KeepAspectRatio'), enum(Qt, 'SmoothTransformation'))


def warn_icon():
    p = QtGui.QPixmap(14, 14); p.fill(QtGui.QColor(0, 0, 0, 0))
    g = QtGui.QPainter(p); g.setRenderHint(enum(QtGui.QPainter, 'Antialiasing'))
    g.setBrush(QtGui.QColor('#f6b73c')); g.setPen(enum(Qt, 'NoPen'))
    g.drawPolygon(QtGui.QPolygonF([QtCore.QPointF(7, 1), QtCore.QPointF(13, 12.5), QtCore.QPointF(1, 12.5)]))
    g.setPen(QtGui.QPen(QtGui.QColor('#232629'), 1.6)); g.drawLine(QtCore.QPointF(7, 5), QtCore.QPointF(7, 8.5)); g.drawPoint(QtCore.QPointF(7, 10))
    g.end()
    return QtGui.QIcon(p)


def para(text, dim=False):
    l = W.QLabel(text); l.setWordWrap(True); l.setAlignment(JUSTIFY | enum(Qt, 'AlignTop'))
    l.setTextFormat(enum(Qt, 'RichText')); l.setOpenExternalLinks(True)
    l.setMinimumWidth(40)
    sp = l.sizePolicy(); sp.setHorizontalPolicy(enum(W.QSizePolicy, 'Ignored')); l.setSizePolicy(sp)
    if dim:
        l.setStyleSheet('color: %s;' % DIM)
    return l


def words(t):
    return len(re.findall(r'\S+', t or ''))


class Panel(W.QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.busy = False
        self.files = []  # [{'file', 'kind', 'notes'}]
        self.stack = W.QStackedWidget(self)
        lay = W.QVBoxLayout(self); lay.setContentsMargins(0, 0, 0, 0); lay.addWidget(self.stack)
        self.main = self._build_main()
        self.stack.addWidget(self.main)
        self.pages = {}
        for key, title, builder in (('about', 'About', self._about), ('carry', 'What carries over', self._carry),
                                    ('changelog', 'Changelog', self._changelog),
                                    ('report', 'Report a problem', lambda: self._form(True)),
                                    ('request', 'Request a feature', lambda: self._form(False))):
            pg = self._page(title, builder(), scroll=key in ('about', 'carry', 'changelog'))
            self.pages[key] = pg; self.stack.addWidget(pg)
        self._refresh()

    # ------------------------------------------------------------ main page
    def _build_main(self):
        w = W.QWidget(); v = W.QVBoxLayout(w); v.setContentsMargins(8, 8, 8, 8); v.setSpacing(6)
        head = W.QHBoxLayout()
        logo = W.QLabel(); logo.setPixmap(pix('logo', 22)); head.addWidget(logo)
        t = W.QLabel('BrushPort'); f = t.font(); f.setBold(True); f.setPointSizeF(f.pointSizeF() * 1.15); t.setFont(f)
        head.addWidget(t); head.addStretch(1)
        self.count = W.QLabel(''); self.count.setStyleSheet('color: %s;' % DIM); head.addWidget(self.count)
        v.addLayout(head)

        self.body = W.QStackedWidget()
        # empty state
        empty = W.QFrame(); empty.setObjectName('drop')
        empty.setStyleSheet('#drop { border: 1px dashed palette(mid); border-radius: 6px; }')
        ev = W.QVBoxLayout(empty); ev.addStretch(1)
        icons = W.QHBoxLayout(); icons.addStretch(1)
        for n in ('photoshop', 'procreate', 'csp'):
            l = W.QLabel(); l.setPixmap(pix(n, 34)); icons.addWidget(l)
        icons.addStretch(1); ev.addLayout(icons)
        msg = W.QLabel('<b>Add Photoshop, Procreate or<br>Clip Studio Paint brushes</b>'); msg.setAlignment(enum(Qt, 'AlignCenter'))
        ev.addWidget(msg)
        ext = W.QLabel('.abr · .brushset · .brush · .sut'); ext.setAlignment(enum(Qt, 'AlignCenter'))
        ext.setStyleSheet('color: %s;' % DIM); ev.addWidget(ext)
        b = W.QPushButton('Choose files…'); b.clicked.connect(self.choose)
        row = W.QHBoxLayout(); row.addStretch(1); row.addWidget(b); row.addStretch(1); ev.addLayout(row)
        drop = W.QLabel('or drop them here'); drop.setAlignment(enum(Qt, 'AlignCenter')); drop.setStyleSheet('color: %s; font-size: 11px;' % DIM)
        ev.addWidget(drop); ev.addStretch(1)
        self.body.addWidget(empty)
        # list state
        lw = W.QWidget(); lv = W.QVBoxLayout(lw); lv.setContentsMargins(0, 0, 0, 0); lv.setSpacing(6)
        addrow = W.QHBoxLayout(); add = W.QPushButton('+ Add files'); add.clicked.connect(self.choose)
        addrow.addWidget(add); addrow.addStretch(1); lv.addLayout(addrow)
        self.tree = W.QTreeWidget(); self.tree.setColumnCount(2); self.tree.setHeaderHidden(True)
        self.tree.setIconSize(QtCore.QSize(92, 22)); self.tree.setRootIsDecorated(True)
        self.tree.setEditTriggers(enum(W.QAbstractItemView, 'EditKeyPressed') | enum(W.QAbstractItemView, 'DoubleClicked'))
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0, enum(W.QHeaderView, 'Stretch'))
        self.tree.header().setSectionResizeMode(1, enum(W.QHeaderView, 'ResizeToContents'))
        self.tree.itemChanged.connect(self._changed)
        self.tree.currentItemChanged.connect(self._show_notes)
        self.tree.setContextMenuPolicy(enum(Qt, 'CustomContextMenu'))
        self.tree.customContextMenuRequested.connect(self._context)
        lv.addWidget(self.tree, 1)
        self.notes = W.QLabel('Click a brush to see what changed when it was converted.')
        self.notes.setWordWrap(True); self.notes.setAlignment(JUSTIFY | enum(Qt, 'AlignTop'))
        self.notes.setMinimumHeight(48); self.notes.setStyleSheet('color: %s; padding: 4px;' % DIM)
        lv.addWidget(self.notes)
        self.body.addWidget(lw)
        v.addWidget(self.body, 1)

        self.progress = W.QProgressBar(); self.progress.setTextVisible(True); self.progress.hide(); v.addWidget(self.progress)
        self.toast = W.QLabel(); self.toast.setWordWrap(True); self.toast.hide()
        v.addWidget(self.toast)
        self.tag = W.QCheckBox('Tag brushes with their set name')
        self.tag.setChecked(Krita.instance().readSetting('BrushPort', 'tagBySet', 'true') != 'false')
        self.tag.toggled.connect(lambda on: Krita.instance().writeSetting('BrushPort', 'tagBySet', 'true' if on else 'false'))
        v.addWidget(self.tag)
        bottom = W.QHBoxLayout()
        self.more = W.QToolButton(); self.more.setText('•••'); self.more.setToolTip('More')
        self.more.setPopupMode(enum(W.QToolButton, 'InstantPopup'))
        self.more.setStyleSheet('QToolButton::menu-indicator { image: none; width: 0px; } QToolButton { padding: 2px 8px; }')
        m = W.QMenu(self.more)
        self.act_save = m.addAction('Export as Krita bundle (.bundle)…', self.save_bundles)
        self.act_clear = m.addAction('Clear list', self.clear)
        m.addSeparator()
        for key, label in (('about', 'About'), ('carry', 'What carries over'), ('changelog', 'Changelog'),
                           ('report', 'Report a problem'), ('request', 'Request a feature')):
            m.addAction(label, lambda k=key: self.open_page(k))
        self.more.setMenu(m); bottom.addWidget(self.more)
        self.go = W.QPushButton('Import brushes'); self.go.setDefault(True); self.go.clicked.connect(self.import_now)
        self.go.setStyleSheet('QPushButton:enabled { background: palette(highlight); color: palette(highlighted-text); font-weight: 600; padding: 5px; }')
        bottom.addWidget(self.go, 1)
        v.addLayout(bottom)
        return w

    def _page(self, title, content, scroll=True):
        w = W.QWidget(); v = W.QVBoxLayout(w); v.setContentsMargins(8, 8, 8, 8)
        h = W.QHBoxLayout()
        back = W.QToolButton(); back.setText('‹'); back.setToolTip('Back'); back.clicked.connect(lambda: self.stack.setCurrentIndex(0))
        h.addWidget(back)
        t = W.QLabel(title); f = t.font(); f.setBold(True); t.setFont(f); h.addWidget(t); h.addStretch(1)
        v.addLayout(h)
        if not scroll:
            v.addWidget(content, 1)
            return w
        sc = W.QScrollArea(); sc.setWidgetResizable(True); sc.setFrameShape(enum(W.QFrame, 'NoFrame'))
        sc.setHorizontalScrollBarPolicy(enum(Qt, 'ScrollBarAlwaysOff'))
        content.setSizePolicy(enum(W.QSizePolicy, 'Ignored'), enum(W.QSizePolicy, 'Preferred'))
        sc.setWidget(content); v.addWidget(sc, 1)
        return w

    def open_page(self, key):
        self.stack.setCurrentWidget(self.pages[key])

    # ------------------------------------------------------------ pages
    def _box(self, title, text):
        f = W.QFrame(); f.setObjectName('box'); f.setStyleSheet('#box { border: 1px solid palette(mid); border-radius: 6px; }')
        v = W.QVBoxLayout(f); v.addWidget(para('<b>%s</b><br>%s' % (title, text)))
        return f

    def _about(self):
        w = W.QWidget(); v = W.QVBoxLayout(w); v.setSpacing(8)
        logo = W.QLabel(); logo.setPixmap(pix('logo', 56)); logo.setAlignment(enum(Qt, 'AlignCenter')); v.addWidget(logo)
        t = W.QLabel('<b style="font-size:15px">BrushPort for Krita</b><br>Version %s' % VERSION); t.setAlignment(enum(Qt, 'AlignCenter')); v.addWidget(t)
        v.addWidget(para('Brings your Photoshop, Procreate and Clip Studio Paint brushes into Krita, with their tips, '
                         'textures and dynamics, so you can keep painting with the brushes you love.'))
        v.addWidget(para('Krita can only load the tip shapes from .abr files. BrushPort brings in the full brush, with its spacing, '
                         'pressure, textures and dual brushes, ready to paint with.'))
        grid = W.QFormLayout(); grid.setRowWrapPolicy(enum(W.QFormLayout, 'WrapLongRows'))
        for k, val in (('Imports', '.abr · .brushset · .brush · .sut'), ('Adds to', 'Krita brush presets, tagged by set'),
                       ('Requires', 'Krita 5.2 or newer'), ('Runs on', 'Windows. Mac and Linux in beta'), ('Made by', 'Sam'), ('Contact', CONTACT)):
            a = W.QLabel(k); a.setStyleSheet('color: %s;' % DIM); b2 = W.QLabel(val); b2.setWordWrap(True); grid.addRow(a, b2)
        v.addLayout(grid)
        row = W.QVBoxLayout()
        for label, key in (('What carries over', 'carry'), ('Report a problem', 'report'), ('Request a feature', 'request')):
            b = W.QPushButton(label); b.clicked.connect(lambda _=False, k=key: self.open_page(k)); row.addWidget(b)
        v.addLayout(row)
        v.addWidget(self._box('Free and open source', 'BrushPort for Krita is free and open source, licensed under the GNU '
                                             'General Public License v3. You are free to use, study, modify and share it under those terms. '
                                             'The full source code is included in the download.'))
        v.addWidget(self._box('Fair use', 'Only convert brushes you own or have the creator’s permission to convert. Many brush '
                                          'packs are licensed for one app or for personal use, so check the licence before converting. '
                                          'Converted brushes are for your own use and must not be shared, resold or redistributed unless '
                                          'the brush licence allows it. BrushPort does not remove or bypass any licence or protection, and '
                                          'you are responsible for how you use it.'))
        v.addWidget(para('Photoshop® is a trademark of Adobe. Procreate® is a trademark of Savage Interactive Pty Ltd. '
                         'Clip Studio Paint® is a trademark of CELSYS, Inc. BrushPort is an independent tool and is not affiliated '
                         'with or endorsed by any of them. Your brush files are converted on your computer and never uploaded.', dim=True))
        v.addStretch(1)
        return w

    def _carry(self):
        w = W.QWidget(); v = W.QVBoxLayout(w); v.setSpacing(8)
        v.addWidget(para('Krita’s brush engine works differently from Photoshop, Procreate and Clip Studio, so most settings come '
                         'across exactly, some are recreated as closely as possible, and a few have no Krita equivalent.'))
        v.addWidget(para('Krita can only load the tip shapes from .abr files. BrushPort brings in the full brush, with its spacing, '
                         'pressure, textures and dual brushes, ready to paint with.'))
        v.addWidget(self._box('<span style="color:#6cc788">✓</span> Carried over',
                              'Tip shape, size, spacing, angle, roundness, pen pressure and tilt, size and angle jitter, rotation that '
                              'follows the stroke, scatter, textures and grain, dual brushes (as Krita masked brushes), opacity and flow, '
                              'colour variation, flipping, blend mode and airbrush.'))
        v.addWidget(self._box('<span style="color:#f6b73c">≈</span> Approximated',
                              'Several tips per step become tighter spacing. Procreate’s built-in shapes and grains, which aren’t '
                              'stored in brush files, are replaced with close look-alikes.'))
        v.addWidget(self._box('<span style="color:#f08a7e">✕</span> Not possible in Krita’s pixel brush',
                              'Wet edges, Photoshop’s Noise option, roundness that changes with pressure, Clip Studio texture rotation '
                              'and ribbon stretching. Brushes that mix wet paint come in as regular brushes.'))
        v.addWidget(para('Brushes that lose something show an amber mark in your list. Click the brush to see exactly what changed.'))
        v.addStretch(1)
        return w

    def _changelog(self):
        w = W.QWidget(); v = W.QVBoxLayout(w)
        for ver, date, items in CHANGELOG:
            v.addWidget(W.QLabel('<b style="font-size:14px">%s</b> &nbsp; <span style="color:%s">%s</span>' % (ver, DIM, date)))
            v.addWidget(para(''.join('• %s<br>' % i for i in items)))
        v.addStretch(1)
        return w

    def _form(self, report):
        w = W.QWidget(); v = W.QVBoxLayout(w); v.setSpacing(6)
        v.addWidget(para('Something didn’t convert right, or Krita showed an error? Tell me what happened and I’ll look into it.'
                         if report else 'Got an idea that would make BrushPort better? I read every request.'))
        text = W.QPlainTextEdit(); text.setPlaceholderText('Which brush, what you expected, and what happened instead' if report
                                                         else 'What should BrushPort do, and how would it help you?')
        text.setMinimumHeight(120); v.addWidget(text)
        counter = W.QLabel('0 / %d words' % MAX_WORDS); counter.setStyleSheet('color: %s; font-size: 11px;' % DIM)
        counter.setAlignment(enum(Qt, 'AlignRight')); v.addWidget(counter)
        text.textChanged.connect(lambda: counter.setText('%d / %d words' % (words(text.toPlainText()), MAX_WORDS)))
        link = diag = None
        if report:
            v.addWidget(para('Link to the brush file (optional)'))
            link = W.QLineEdit(); link.setPlaceholderText('Google Drive, Dropbox or download page'); v.addWidget(link)
            diag = W.QCheckBox('Include technical details'); diag.setChecked(True); v.addWidget(diag)
        v.addWidget(W.QLabel('Your email (optional, if you’d like a reply)'))
        email = W.QLineEdit(); email.setPlaceholderText('you@example.com'); v.addWidget(email)
        send = W.QPushButton('Send report' if report else 'Send request'); v.addWidget(send)
        msg = W.QLabel(); msg.setWordWrap(True); v.addWidget(msg)
        v.addStretch(1)
        send.clicked.connect(lambda: self._send(report, text, link, diag, email, send, msg))
        return w

    def _send(self, report, text, link, diag, email, send, msg):
        body = text.toPlainText().strip(); n = words(body); mail = email.text().strip()
        bad = lambda s: (msg.setStyleSheet('color: #f08a7e;'), msg.setText(s))
        if n < MIN_WORDS:
            return bad('Please describe the problem in 60 to 120 words.' if report else 'Please describe your idea in 60 to 120 words.')
        if n > MAX_WORDS:
            return bad('Please keep it under %d words.' % MAX_WORDS)
        if mail and not re.match(r'^[^\s@]+@[^\s@]+\.[^\s@]+$', mail):
            return bad('That email address doesn’t look right.')
        if report:
            if link.text().strip():
                body += '\n\nBrush link: ' + link.text().strip()
            if diag.isChecked():
                body += '\n\n--- Technical details ---\n' + self.diagnostics()
        else:
            body += '\n\n(BrushPort for Krita %s)' % VERSION
        payload = {'access_key': FORM_KEY, 'from_name': 'BrushPort', 'message': body, 'botcheck': False,
                   'subject': ('BrushPort for Krita problem report (%s)' if report else 'BrushPort for Krita feature request (%s)') % VERSION}
        if mail:
            payload['email'] = mail; payload['replyto'] = mail
        send.setEnabled(False); send.setText('Sending…'); msg.setText('')
        result = {}

        def work():
            try:
                import urllib.request
                try:
                    import ssl
                    ctx = ssl.create_default_context()
                except Exception:
                    raise RuntimeError('this Krita has no secure internet support')
                req = urllib.request.Request(FORM_URL, data=json.dumps(payload).encode(), method='POST',
                                             headers={'Content-Type': 'application/json', 'Accept': 'application/json'})
                with urllib.request.urlopen(req, timeout=20, context=ctx) as r:
                    data = json.loads(r.read().decode() or '{}')
                result['ok'] = data.get('success', True) is not False
                if not result['ok']:
                    result['err'] = data.get('message', 'not accepted')
            except Exception as e:
                result['ok'] = False; result['err'] = str(e)
        th = threading.Thread(target=work, daemon=True); th.start()

        def poll():
            if th.is_alive():
                QtCore.QTimer.singleShot(150, poll); return
            send.setEnabled(True); send.setText('Send report' if report else 'Send request')
            if result.get('ok'):
                msg.setStyleSheet('color: #6cc788;'); msg.setText('Thanks! Your report was sent.' if report else 'Thanks! Your idea was sent.')
                text.setPlainText('')
                if link:
                    link.setText('')
            else:
                bad('Couldn’t send (%s). Check your internet connection, or email %s directly.' % (result.get('err'), CONTACT))
        poll()

    def diagnostics(self):
        lines = ['BrushPort for Krita %s' % VERSION, 'Krita %s' % Krita.instance().version(),
                 'System %s %s, Python %s' % (platform.system(), platform.release(), sys.version.split()[0])]
        for f in self.files:
            lines.append('File: %s (%s, %d brushes)' % (f['file'], f['kind'], f['count']))
            for n in list(dict.fromkeys(f['notes']))[:8]:
                lines.append('  - ' + n)
        if not self.files:
            lines.append('No brush files loaded')
        return '\n'.join(lines)

    # ------------------------------------------------------------ files
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls() and any(u.toLocalFile().lower().endswith(EXTS) for u in e.mimeData().urls()):
            e.acceptProposedAction()

    def dropEvent(self, e):
        self.add_files([u.toLocalFile() for u in e.mimeData().urls() if u.toLocalFile().lower().endswith(EXTS)])

    def choose(self):
        last = Krita.instance().readSetting('BrushPort', 'lastFolder', os.path.expanduser('~'))
        paths, _ = W.QFileDialog.getOpenFileNames(self, 'Choose brushes', last,
                                                  'Brushes (*.abr *.brushset *.brush *.sut);;All files (*)')
        if paths:
            Krita.instance().writeSetting('BrushPort', 'lastFolder', os.path.dirname(paths[0]))
            self.add_files(paths)

    def _pump(self):
        QtWidgets.QApplication.processEvents()

    def add_files(self, paths):
        if self.busy or not paths:
            return
        self.busy = True; self.toast.hide(); self._refresh()
        warn = warn_icon()
        color = self.palette().color(enum(QtGui.QPalette, 'WindowText'))
        rgb = (color.red(), color.green(), color.blue())
        try:
            for path in paths:
                self.progress.show(); self.progress.setRange(0, 0); self.progress.setFormat('Reading %s…' % os.path.basename(path)); self._pump()
                try:
                    s = prepare_file(path)
                except Exception as e:
                    self._error_row(os.path.basename(path), str(e)); continue
                rec = {'file': s['file'], 'kind': s['kind'], 'count': 0, 'notes': []}
                self.files.append(rec)
                nice = s['name'].replace('_', ' ').strip() if s['kind'] == 'photoshop' else s['name']
                top = W.QTreeWidgetItem([nice, '']); top.setToolTip(0, s['file'])
                top.setIcon(0, QtGui.QIcon(pix({'photoshop': 'photoshop', 'procreate': 'procreate', 'csp': 'csp'}[s['kind']], 22)))
                top.setFlags(top.flags() | enum(Qt, 'ItemIsUserCheckable') | enum(Qt, 'ItemIsEditable') | enum(Qt, 'ItemIsAutoTristate'))
                top.setData(0, ROLE, {'set': True})
                self.tree.blockSignals(True); self.tree.addTopLevelItem(top); top.setExpanded(True); self.tree.blockSignals(False)
                total = len(s['jobs'])
                self.progress.setRange(0, max(1, total))
                for i, job in enumerate(s['jobs']):
                    self.progress.setValue(i); self.progress.setFormat('Converting %s  %d / %d' % (s['name'], i + 1, total)); self._pump()
                    b = job()
                    if b is None:
                        continue
                    self.tree.blockSignals(True)
                    if 'error' in b:
                        it = W.QTreeWidgetItem([b['error'], '']); it.setFlags(enum(Qt, 'ItemIsEnabled'))
                        it.setForeground(0, QtGui.QBrush(QtGui.QColor('#f08a7e'))); top.addChild(it)
                        rec['notes'].append('ERROR ' + b['error'])
                    else:
                        b.pop('_raw', None)
                        it = W.QTreeWidgetItem([b['name'], '%d px' % b['diameter']]); it.setToolTip(0, b['name'])
                        it.setIcon(0, QtGui.QIcon(QtGui.QPixmap.fromImage(stroke_preview(b, 184, 44, color=rgb))))
                        it.setFlags(it.flags() | enum(Qt, 'ItemIsUserCheckable'))
                        it.setCheckState(0, CHECKED)
                        it.setData(0, ROLE, {'brush': b})
                        if b['notes']:
                            it.setIcon(1, warn); rec['notes'].extend(b['notes'])
                        top.addChild(it); rec['count'] += 1
                    self.tree.blockSignals(False)
                top.setCheckState(0, CHECKED) if top.childCount() else None
                self._set_count(top)
        except Exception:
            self._error_row('BrushPort', traceback.format_exc(limit=2))
        finally:
            self.progress.hide(); self.busy = False; self._refresh()

    def _error_row(self, name, err):
        it = W.QTreeWidgetItem(['%s: %s' % (name, err), '']); it.setFlags(enum(Qt, 'ItemIsEnabled'))
        it.setForeground(0, QtGui.QBrush(QtGui.QColor('#f08a7e'))); self.tree.addTopLevelItem(it)

    def _set_count(self, top):
        n = sum(1 for i in range(top.childCount()) if isinstance(top.child(i).data(0, ROLE), dict))
        top.setText(1, '%d brush%s' % (n, '' if n == 1 else 'es'))

    def _changed(self, item, col):
        if not self.busy:
            self._refresh()

    def _context(self, pos):
        it = self.tree.itemAt(pos)
        if it is None or it.parent() is not None:
            return
        m = W.QMenu(self)
        m.addAction('Rename…', lambda: self.tree.editItem(it, 0))
        m.addAction('Remove', lambda: (self.tree.takeTopLevelItem(self.tree.indexOfTopLevelItem(it)), self._refresh()))
        m.exec(self.tree.viewport().mapToGlobal(pos)) if hasattr(m, 'exec') else m.exec_(self.tree.viewport().mapToGlobal(pos))

    def _show_notes(self, cur, prev):
        d = cur.data(0, ROLE) if cur else None
        if isinstance(d, dict) and 'brush' in d:
            b = d['brush']
            lines = list(b['notes']) + list(b.get('info', []))
            text = '<b>%s</b><br>' % b['name'] + ('<br>'.join(lines) if lines else 'Everything carried over.')
            self.notes.setText(text)
        else:
            self.notes.setText('Click a brush to see what changed when it was converted.')

    def selected_sets(self):
        out = []
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            d = top.data(0, ROLE)
            if not isinstance(d, dict):
                continue
            bs = []
            for j in range(top.childCount()):
                c = top.child(j); cd = c.data(0, ROLE)
                if isinstance(cd, dict) and c.checkState(0) == CHECKED:
                    b = dict(cd['brush']); b['setName'] = top.text(0).strip() or b['setName']; bs.append(b)
            if bs:
                out.append((top.text(0).strip() or 'Brushes', bs))
        return out

    def _refresh(self):
        has = self.tree.topLevelItemCount() > 0
        self.body.setCurrentIndex(1 if has else 0)
        sets = self.selected_sets() if has else []
        n = sum(len(b) for _, b in sets)
        self.count.setText('%d set%s · %d selected' % (self.tree.topLevelItemCount(), '' if self.tree.topLevelItemCount() == 1 else 's', n) if has else '')
        self.go.setText('Import %d brush%s' % (n, '' if n == 1 else 'es') if n else 'Import brushes')
        self.go.setEnabled(n > 0 and not self.busy)
        self.act_save.setEnabled(n > 0 and not self.busy)
        self.act_clear.setEnabled(has and not self.busy)

    def clear(self):
        self.tree.clear(); self.files = []; self.toast.hide(); self._refresh()

    def _toast(self, text, ok=True):
        self.toast.setText(text)
        self.toast.setStyleSheet('background: %s; color: white; border-radius: 4px; padding: 7px;' % ('#2e6b3e' if ok else '#8a3a32'))
        self.toast.show()

    # ------------------------------------------------------------ actions
    def _progress(self, done, total):
        self.progress.setRange(0, total); self.progress.setValue(done)
        self.progress.setFormat('Building Krita brushes  %d / %d' % (done, total)); self._pump()

    def import_now(self):
        sets = self.selected_sets()
        if not sets or self.busy:
            return
        self.busy = True; self._refresh(); self.toast.hide(); self.progress.show()
        try:
            how, n = installer.install(sets, self.tag.isChecked(), self._progress)
            where = ('under the tag “%s”' % sets[0][0]) if (self.tag.isChecked() and len(sets) == 1) else \
                    ('under their set names' if self.tag.isChecked() else 'under the tag “BrushPort”')
            self._toast('%d brush%s added. Restart Krita once to see them in Brush Presets %s.'
                        % (n, '' if n == 1 else 'es', where))
        except Exception as e:
            self._toast('Couldn’t add the brushes: %s' % e, ok=False)
        finally:
            self.progress.hide(); self.busy = False; self._refresh()

    def save_bundles(self):
        sets = self.selected_sets()
        if not sets or self.busy:
            return
        last = Krita.instance().readSetting('BrushPort', 'saveFolder', os.path.expanduser('~'))
        folder = W.QFileDialog.getExistingDirectory(self, 'Choose where to export the Krita bundles', last)
        if not folder:
            return
        Krita.instance().writeSetting('BrushPort', 'saveFolder', folder)
        self.busy = True; self._refresh(); self.progress.show()
        try:
            paths = installer.make_bundles(sets, self.tag.isChecked(), folder, self._progress, export=True)
            self._toast('Exported %d bundle%s to %s. Anyone can add them in Krita with Settings > Manage Resource Libraries > Import.'
                        % (len(paths), '' if len(paths) == 1 else 's', folder))
        except Exception as e:
            self._toast('Couldn’t save: %s' % e, ok=False)
        finally:
            self.progress.hide(); self.busy = False; self._refresh()


class BrushPortDocker(DockWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('BrushPort')
        self.setWidget(Panel(self))

    def canvasChanged(self, canvas):
        pass
