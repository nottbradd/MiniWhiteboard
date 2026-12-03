"""Check whether a DWM thumbnail can supply the *visible* sharp desktop to a rim.

Opt-in Windows desktop experiment. The only named application source is our own
separate moving-line fixture. Unknown shell pixels are measured in memory only.
"""
import argparse
import ctypes as C
from ctypes import wintypes as W
import json
import math
from pathlib import Path
import statistics

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from mini_whiteboard.geometry import Rect
from mini_whiteboard.platform.windows import native
from .glass_optics import BOTTOM, RIGHT, RemoteBackground, line_y


class Properties(C.Structure):
    _fields_ = [('flags', W.DWORD), ('destination', W.RECT), ('source', W.RECT),
                ('opacity', W.BYTE), ('visible', W.BOOL), ('client_only', W.BOOL)]


class Thumbnails:
    def __init__(self, destination):
        self.destination = destination
        self.handles = []
        dwm = C.WinDLL('dwmapi')
        self.register = native.bind(dwm, 'DwmRegisterThumbnail', C.c_long, W.HWND, W.HWND, C.POINTER(W.HANDLE))
        self.update = native.bind(dwm, 'DwmUpdateThumbnailProperties', C.c_long, W.HANDLE, C.POINTER(Properties))
        self.unregister = native.bind(dwm, 'DwmUnregisterThumbnail', C.c_long, W.HANDLE)

    def add(self, hwnd, source, dest):
        handle = W.HANDLE()
        status = self.register(self.destination, hwnd, C.byref(handle))
        if status:
            raise OSError(f'DwmRegisterThumbnail 0x{status & 0xffffffff:08x}')
        self.handles.append(handle)
        props = Properties(0x1f, W.RECT(*dest), W.RECT(*source), 255, True, False)
        status = self.update(handle, C.byref(props))
        if status:
            raise OSError(f'DwmUpdateThumbnailProperties 0x{status & 0xffffffff:08x}')

    def clear(self):
        for handle in self.handles:
            self.unregister(handle)
        self.handles.clear()


def tile(colour):
    panel = QWidget(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
    panel.setStyleSheet(f'background-color: {colour}')
    panel.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    return panel


def optical_signal(poses, scale):
    bare, *lines = poses
    result = []
    for phase, line in zip((0,12), lines):
        diff = np.abs(line.astype(float) - bare).mean(axis=2)
        track = []
        for x in range(6, diff.shape[1]-6):
            global_x = RIGHT - 65 + x/scale
            y = (line_y(global_x, phase) - (BOTTOM - 80))*scale
            ys = np.arange(max(0,round(y-23*scale)), min(len(diff),round(y+23*scale)+1))
            sig = diff[ys,x]
            if len(sig) and sig.max() >= 45:
                weights = np.maximum(0, sig - sig.max()*.05)
                centre = np.average(ys, weights=weights)
                track.append((round(x/scale,2), round((centre-y)/scale,2),
                              round(float(np.sqrt(np.average((ys-centre)**2,weights=weights)))/scale,2)))
        result.append(track)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    folder = parser.parse_args().output
    folder.mkdir(exist_ok=True,parents=True)
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    bg = RemoteBackground()
    bg.palette_name = 'reel'
    cover, receiver = tile('#137866'), tile('#181818')
    position = bg.origin
    scale = bg.ratio
    rect = Rect(*(round(v*scale) for v in (position.x()+RIGHT-65,position.y()+BOTTOM-80,88,105)))
    geometry = (position.x()+RIGHT-65,position.y()+BOTTOM-80,88,105)
    cover.setGeometry(*geometry)
    receiver.setGeometry(*geometry)
    get_window = native.bind(native.user32, 'WindowFromPoint', W.HWND, W.POINT)
    get_pid = native.bind(native.user32, 'GetWindowThreadProcessId', W.DWORD, W.HWND, C.POINTER(W.DWORD))
    get_rect = native.bind(native.user32, 'GetWindowRect', W.BOOL, W.HWND, C.POINTER(W.RECT))
    fixture = get_window(W.POINT(rect.x,rect.y))
    pid = W.DWORD()
    get_pid(fixture,C.byref(pid))
    if pid.value != bg.pid:
        bg.close()
        raise RuntimeError('The separate test window is not visible')
    thumbs = Thumbnails(int(receiver.winId()))
    report = {'scale':scale,'fixture_pid':pid.value,'trials':{}}

    def capture(expected):
        for x,y in ((2,2),(rect.width-3,rect.height-3),(rect.width//2,rect.height//2)):
            if get_window(W.POINT(rect.x+x,rect.y+y)) != expected:
                raise RuntimeError('The camera region was covered by another window')
        from PySide6.QtGui import QImage
        image = native.capture_rect(rect).convertToFormat(QImage.Format.Format_RGB888)
        return np.frombuffer(image.constBits(),np.uint8).reshape(image.height(),image.bytesPerLine())[:,:3*image.width()].reshape(image.height(),image.width(),3).copy()

    def photograph(expected):
        frames = []
        for phase in (None,0,12):
            bg.phase = phase
            bg.update()
            QTest.qWait(180)
            frames.append(capture(expected))
        return frames

    try:
        raw = photograph(fixture)
        clean = optical_signal(raw,scale)
        assert min(map(len,clean))>60*scale
        cover.show()
        cover.raise_()
        QTest.qWait(150)
        covered = capture(int(cover.winId()))
        cover.hide()
        receiver.show()
        receiver.raise_()
        QTest.qWait(200)
        sources = [('desktop',native.bind(native.user32,'GetDesktopWindow',W.HWND)()),
                   ('shell',native.bind(native.user32,'GetShellWindow',W.HWND)()),('named-fixture',fixture)]
        for name,hwnd in sources:
            if not hwnd:
                report['trials'][name] = {'status':'No source window'}
                continue
            src = W.RECT()
            if not get_rect(hwnd,C.byref(src)):
                raise C.WinError()
            left, top = rect.x-src.left,rect.y-src.top
            for mode in ('identity','rim'):
                row = report['trials'][name+'-'+mode] = {}
                try:
                    for x in range(0, rect.width, max(1,round(2*scale)) if mode=='rim' else rect.width):
                        end = min(rect.width,x+max(1,round(2*scale))) if mode=='rim' else rect.width
                        # A known source displacement over 24 points of the probe.
                        amount = (x/scale-39)/24
                        shift = round(8*scale*math.sin(math.pi*amount)) if 0<amount<1 else 0
                        thumbs.add(hwnd,(left+x,top-shift,left+end,top+rect.height-shift),
                                   (x,0,end,rect.height))
                    poses = photograph(int(receiver.winId()))
                    tracked = optical_signal(poses,scale)
                    row['line_columns'] = list(map(len,tracked))
                    for band,lo,hi in [('clear',8,35),('rim',47,55)]:
                        delta,spread = [],[]
                        for observed,reference in zip(tracked,clean):
                            ref = {x:y for x,y,_ in reference}
                            rows = [(y-ref[x],width) for x,y,width in observed if x in ref and lo<=x<=hi]
                            if rows:
                                delta.append(round(statistics.median(v for v,_ in rows),2))
                                spread.append(round(statistics.median(v for _,v in rows),2))
                        row[band+'_displacement_px'] = delta
                        row[band+'_width_sd_px'] = spread
                    cover.show()
                    cover.raise_()
                    receiver.raise_()
                    QTest.qWait(220)
                    occluded = capture(int(receiver.winId()))
                    receiver.hide()
                    QTest.qWait(150)
                    observed_cover = capture(int(cover.winId()))
                    if not np.array_equal(observed_cover[15:-15,15:-15],covered[15:-15,15:-15]):
                        raise RuntimeError('The intervening window failed to cover the source')
                    receiver.show()
                    receiver.raise_()
                    row['intervening_window_verified'] = True
                    # A true desktop source must replace the hidden line with the intervening tile.
                    row['covered_patch_mean_abs_rgb_error'] = round(float(np.abs(
                        occluded[15:-15,15:-15].astype(float)-covered[15:-15,15:-15]).mean()),2)
                    row['visible_backdrop'] = (min(map(len,tracked))>60*scale and
                                               row['covered_patch_mean_abs_rgb_error']<4)
                    if name=='named-fixture':
                        from PIL import Image
                        for label,frame in zip(('bare','0','12'),poses):
                            Image.fromarray(frame).save(folder/f'fixture-{mode}-{label}.png')
                        Image.fromarray(occluded).save(folder/f'fixture-{mode}-occluded.png')
                except OSError as exc:
                    row['error'] = str(exc)
                finally:
                    cover.hide()
                    thumbs.clear()
        report['uncovered_width_sd_px'] = [statistics.median(width for _,_,width in t) for t in clean]
    finally:
        thumbs.clear()
        cover.close()
        receiver.close()
        bg.close()
        app.processEvents()
        (folder/'dwm-probe.json').write_text(json.dumps(report,indent=2))
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
