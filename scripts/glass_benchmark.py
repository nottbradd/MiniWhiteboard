"""Run the same native, paced input and idle workload against either checkout."""
import argparse
import json
import math
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
import time


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('source', type=Path)
    p.add_argument('output', type=Path)
    p.add_argument('themes', nargs='+')
    p.add_argument('--idle-seconds', type=int, default=4, choices=range(1,61), metavar='1..60')
    p.add_argument('--gpu', action='store_true', help='Sample device-wide idle GPU usage in a separate process')
    args = p.parse_args()
    sys.path.insert(0, str(args.source.resolve()))
    from PySide6.QtCore import QEvent, QEventLoop, QObject, QPointF, QTimer, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication
    from mini_whiteboard.board import BoardWindow
    from mini_whiteboard.geometry import Rect
    from mini_whiteboard.snapping import SnapPreferences

    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    class Paints(QObject):
        def __init__(self, board):
            super().__init__()
            self.n = 0
            self.started = None
            self.events = []
            self.roles = {board: 'board', board.canvas: 'canvas', board.minus: 'minimise',
                          board.remove: 'close', board.windowHandle(): 'window'}
            for widget in self.roles:
                widget.installEventFilter(self)

        def eventFilter(self, watched, event):
            kind = event.type()
            if kind == QEvent.Type.Paint and self.roles[watched] != 'window':
                self.n += 1
            if self.started is not None and len(self.events) < 128 and kind in (
                QEvent.Type.Paint, QEvent.Type.Expose, QEvent.Type.UpdateRequest,
                QEvent.Type.WindowActivate, QEvent.Type.WindowDeactivate, QEvent.Type.Resize
            ):
                self.events.append((round((time.perf_counter()-self.started)*1000,1),
                                    self.roles[watched],kind.name))
            return False

    def rest(ms):
        loop = QEventLoop()
        QTimer.singleShot(ms, loop.quit)
        loop.exec()

    report = {}
    for theme in args.themes:
        prefs = SnapPreferences()
        prefs.set_theme(theme)
        b = BoardWindow('Mini Whiteboard', prefs)
        b.place(Rect(85, 95, 580, 330))
        counter = Paints(b)
        rest(600)
        counter.n = 0
        gpu = None
        missing_driver = sys.platform == 'win32' and not shutil.which('nvidia-smi')
        if args.gpu and not missing_driver:
            gpu = subprocess.Popen([sys.executable, str(Path(__file__).with_name('glass_gpu_sample.py')),
                                    str(args.idle_seconds)], stdout=subprocess.PIPE, text=True,
                                   creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        wall, cpu = time.perf_counter(), time.process_time()
        counter.started = wall
        rest(1000*args.idle_seconds)
        duration = time.perf_counter() - wall
        counter.started = None
        idle = dict(duration_s=duration, process_cpu_s=time.process_time()-cpu, paints=counter.n,
                    events_ms=counter.events)
        if args.gpu and missing_driver:
            idle['gpu'] = {'status': 'unavailable', 'reason': 'No supported device counter on this adapter'}
        if gpu is not None:
            try:
                output, _ = gpu.communicate(timeout=8)
                idle['gpu'] = json.loads(output)
            except (subprocess.TimeoutExpired, ValueError):
                gpu.kill()
                gpu.communicate()
                idle['gpu'] = {'status': 'unavailable', 'reason': 'No timely driver measurement'}
        def send(kind, x, y):
            point = QPointF(x, y)
            btn = Qt.MouseButton.LeftButton
            e = QMouseEvent(kind, point, QPointF(b.canvas.mapToGlobal(point.toPoint())),
                            Qt.MouseButton.NoButton if kind == QEvent.Type.MouseMove else btn,
                            Qt.MouseButton.NoButton if kind == QEvent.Type.MouseButtonRelease else btn,
                            Qt.KeyboardModifier.NoModifier)
            app.sendEvent(b.canvas, e)
        if sys.platform == 'win32' and not b.isActiveWindow():
            from scripts.glass_controls_review import activate_owned_board
            activate_owned_board(b)
        send(QEvent.Type.MouseButtonPress, 45, 110)
        times, intervals = [], []
        count = 0
        last_tick = None
        loop = QEventLoop()
        timer = QTimer()
        timer.setTimerType(Qt.TimerType.PreciseTimer)
        def tick():
            nonlocal count, last_tick
            start = time.perf_counter()
            if last_tick is not None:
                intervals.append((start-last_tick)*1000)
            last_tick = start
            for _ in range(4):
                count += 1
                send(QEvent.Type.MouseMove, 45+abs((count%800)-400), 115+59*math.sin(count*.021))
            # Drain posted paints just as the normal event loop does between input batches.
            app.sendPostedEvents(None, QEvent.Type.UpdateRequest)
            times.append((time.perf_counter()-start)*1000)
            if count == 1200:
                timer.stop()
                loop.quit()
        timer.timeout.connect(tick)
        counter.n = 0
        wall, cpu = time.perf_counter(), time.process_time()
        timer.start(16)
        loop.exec()
        send(QEvent.Type.MouseButtonRelease, 45+abs((count%800)-400), 115+59*math.sin(count*.021))
        app.processEvents()
        objects = b.canvas.document.objects
        if len(objects) != 1 or len(getattr(objects[0], 'points', ())) < 1200:
            detail = dict(theme=theme, dispatched=count, objects=len(objects), active=b.isActiveWindow(),
                          points=[len(getattr(item, 'points', ())) for item in objects], idle=idle)
            raise RuntimeError('Incomplete paced stroke: '+json.dumps(detail))
        def p95(samples):
            return sorted(samples)[math.ceil(.95*len(samples))-1]
        report[theme] = dict(native=b.native_glass, idle=idle, drawing=dict(
            samples=count, committed_points=len(b.canvas.document.objects[0].points), paints=counter.n,
            duration_s=time.perf_counter()-wall, process_cpu_s=time.process_time()-cpu,
            batch_median_ms=statistics.median(times), batch_p95_ms=p95(times),
            batch_max_ms=max(times), interval_p95_ms=p95(intervals)))
        b.close()
        b.deleteLater()
        app.processEvents()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()
