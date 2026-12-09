#!/usr/bin/env python3
# Helper (not part of upstream BrushPort): convert brush files to Krita .bundle
# files without running Krita. The bundles are then imported in Krita via
# Settings > Manage Resource Libraries > Import.
#
# Usage:
#   pip install PyQt5            # one-time (or PyQt6)
#   python3 convert_headless.py /path/to/walls.sut [more files...] [-o outdir]
import argparse, os, sys, types

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# brushport/__init__.py imports the `krita` module at package level (it is a
# Krita plugin). The engine doesn't need Krita, so stub it before importing.
_stub = types.ModuleType('krita')


class _StubApp:
    def addDockWidgetFactory(self, *a, **k):
        pass


class _Krita:
    @staticmethod
    def instance():
        return _StubApp()


class _DockWidget:
    pass


class _DockWidgetFactory:
    def __init__(self, *a, **k):
        pass


class _DockWidgetFactoryBase:
    DockRight = 0


_stub.Krita = _Krita
_stub.DockWidget = _DockWidget
_stub.DockWidgetFactory = _DockWidgetFactory
_stub.DockWidgetFactoryBase = _DockWidgetFactoryBase
sys.modules['krita'] = _stub

from brushport.library import prepare_file
from brushport.engine.krita_writer import build_preset, build_bundle


def main():
    ap = argparse.ArgumentParser(description='Convert .sut/.abr/.brushset files to Krita .bundle files headlessly.')
    ap.add_argument('files', nargs='+', help='brush files to convert')
    ap.add_argument('-o', '--outdir', default='.', help='where to write .bundle files')
    args = ap.parse_args()
    os.makedirs(args.outdir, exist_ok=True)

    for path in args.files:
        try:
            s = prepare_file(path)
        except Exception as e:
            print('%s: could not read: %s' % (os.path.basename(path), e))
            continue
        items, ok, failed = [], 0, 0
        for i, job in enumerate(s['jobs']):
            b = job()
            if b is None:
                continue
            if 'error' in b:
                failed += 1
                print('  ERROR %s: %s' % (os.path.basename(path), b['error']))
                continue
            for note in b.get('notes', []):
                print('  NOTE  %s: %s' % (b['name'], note))
            kpp, fn, res, notes = build_preset(b, '%03d' % i)
            for note in notes:
                print('  NOTE  %s: %s' % (b['name'], note))
            items.append((kpp, fn, res))
            ok += 1
        if not items:
            print('%s: no brushes converted' % s['file'])
            continue
        out = os.path.join(args.outdir, 'BrushPort - %s.bundle' % s['name'])
        n = 2
        while os.path.exists(out):
            out = os.path.join(args.outdir, 'BrushPort - %s (%d).bundle' % (s['name'], n))
            n += 1
        with open(out, 'wb') as f:
            f.write(build_bundle(s['name'], items))
        print('%s: %d brush(es) -> %s (%d failed)' % (s['file'], ok, out, failed))


if __name__ == '__main__':
    main()
