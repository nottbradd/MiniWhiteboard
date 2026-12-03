"""Photograph the glass finishes while a separate native window moves underneath."""
import argparse
from dataclasses import astuple
import json
import os
from pathlib import Path
import sys

from PySide6.QtGui import QPainterPath
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from mini_whiteboard.appearance import FROSTED, LIQUID
from mini_whiteboard.board import BoardWindow
from mini_whiteboard.document import Shape, Stroke, Text
from mini_whiteboard.floating_tools import FloatingTools
from mini_whiteboard.geometry import Rect
from mini_whiteboard.platform import get_platform
from mini_whiteboard.snapping import SnapPreferences
from .glass_controls_review import activate_owned_board
from .glass_optics import RemoteBackground, LEFT, TOP, BOARD_W, BOARD_H
from .glass_reel_review import take_frame


def draw_example(canvas):
    path = QPainterPath()
    path.moveTo(35,173)
    path.cubicTo(58,153,89,133,83,155)
    path.cubicTo(68,179,93,168,116,158)
    path.cubicTo(145,146,138,167,173,151)
    points = tuple(path.pointAtPercent(i/70).toTuple() for i in range(71))
    canvas.document.commit((
        Text((44,49), 'Sketch a few ideas', size=22),
        Stroke(points, width=2),
        Shape('Arrow',(246,128),(302,117),2),
        Shape('Ellipse',(324,99),(386,144),2,color='#176ded'),
    ), 'Glass review example')
    canvas.scene.sync(canvas.document.objects)
    canvas.update()


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument('output',type=Path)
    folder = args.parse_args().output
    folder.mkdir(parents=True,exist_ok=True)
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    platform, prefs = get_platform(), SnapPreferences()
    bg = RemoteBackground(travel=32)
    board = BoardWindow('Mini Whiteboard',prefs,platform)
    manager = FloatingTools(app,prefs)
    manager.add_board(board)
    prefs.set_floating_tools(True)
    scale = bg.ratio if sys.platform=='win32' else 1
    x,y = bg.origin.toTuple()
    bounds = Rect(*(round(v*scale) for v in (x+LEFT,y+TOP,BOARD_W,BOARD_H)))
    report = {'board_pid':os.getpid(),'background_pid':bg.pid,'finishes':{},
              'board_bounds':astuple(bounds),'display_scale':bg.ratio}
    assert bg.pid!=os.getpid()
    try:
        bg.palette_name = 'paper'
        bg.phase = 0
        draw_example(board.canvas)
        for name,finish in (('uncovered',None),('white','White'),('liquid',LIQUID),('frosted',FROSTED)):
            if finish:
                prefs.set_theme(finish)
                if not board.isVisible():
                    board.place(bounds)
                activate_owned_board(board)
                manager.activate(board)
                manager.refresh()
                QTest.qWait(400)
                assert manager.palette is not None and manager.palette.isVisible()
            native = (board.native_glass or ('White' if finish=='White' else 'Opaque')) if finish else None
            row = report['finishes'][name] = {'selected':finish,'rendered':native,'background_positions':[]}
            for i,offset in enumerate(range(-24,25,3)):
                bg.offset = offset
                row['background_positions'].append(bg.update())
                if finish and board.physical_paper_rect()!=bounds:
                    raise RuntimeError('The board moved during the backdrop recording')
                take_frame(bg,folder/f'{name}-{i:02}.png')
    finally:
        (folder/'moving-window.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
        manager.close()
        board.close()
        bg.close()
        app.processEvents()


if __name__=='__main__':
    main()
