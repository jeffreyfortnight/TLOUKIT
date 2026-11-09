"""Render the in-app 3D preview to a PNG without opening the GUI.

The Characters preview is a QOpenGLWidget with its own shader, so a change to
that shader cannot be checked by unit tests (the test suite runs on the
`offscreen` Qt platform, which has no GL context). This tool drives the real
`model_viewer.ModelViewer` — same shader, same texture upload, same camera —
and writes what the owner would see, which is how the 2026-11-08 "clay hair"
defect was measured and then verified fixed.

    python tools/preview_snapshot.py <model.glb> <out.png> [--closeup] [--size 1100x800]

--closeup frames the head, which is where alpha-tested hair, lashes and brows
are decided. Needs a real desktop session (not QT_QPA_PLATFORM=offscreen).
"""
import argparse
import os
import pathlib
import sys

APP = pathlib.Path(__file__).resolve().parents[1] / 'app'
sys.path.insert(0, str(APP))
os.environ.setdefault('TLOUKIT_DATA_DIR', str(APP.parents[1] / 'TLOUKIT_Data'))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('glb', help='exported model GLB')
    ap.add_argument('out', help='destination PNG')
    ap.add_argument('--closeup', action='store_true', help='frame the head instead of the whole model')
    ap.add_argument('--yaw', type=float, default=0.0, help='camera yaw in degrees (0 = facing the model)')
    ap.add_argument('--hair-axis', type=int, default=-1, choices=(-1, 0, 1),
                    help='hair highlight: -1 wide sheen, 0 strand along U, 1 along V')
    ap.add_argument('--pitch', type=float, default=0.0, help='camera pitch in degrees')
    ap.add_argument('--size', default='1100x800', help='canvas size, e.g. 1100x800')
    ap.add_argument('--timeout', type=float, default=60.0, help='give up after N seconds')
    args = ap.parse_args(argv)

    width, height = (int(v) for v in args.size.lower().split('x'))
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import QTimer
    from PySide6.QtGui import QVector3D
    import model_viewer

    app = QApplication([])
    viewer = model_viewer.ModelViewer()
    viewer.resize(width, height)
    viewer.show()
    state = {'shot': False}

    def poll():
        if state['shot']:
            return
        status = viewer.status
        if status.get('error'):
            print('ERROR:', status['error'])
            app.quit()
            return
        if not status.get('loaded') or not status.get('frames'):
            return
        state['shot'] = True
        canvas = viewer.canvas
        if args.closeup:
            canvas.distance = canvas.radius * 0.66
            canvas.pan = QVector3D(0.0, canvas.radius * 0.74, 0.0)
        canvas.set_hair_axis(args.hair_axis)
        canvas.yaw = args.yaw
        canvas.pitch = args.pitch
        canvas.update()
        canvas.repaint()
        out = pathlib.Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        canvas.grabFramebuffer().save(str(out))
        print('saved', out)
        print({k: v for k, v in status.items() if k != 'frames'})
        app.quit()

    timer = QTimer()
    timer.timeout.connect(poll)
    timer.start(150)
    QTimer.singleShot(int(args.timeout * 1000), app.quit)
    viewer.load_glb(args.glb)
    app.exec()
    return 0 if state['shot'] else 1


if __name__ == '__main__':
    sys.exit(main())
