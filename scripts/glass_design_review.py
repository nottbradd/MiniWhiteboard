"""Photograph the glass finishes while a separate native window moves underneath."""
import argparse
from dataclasses import astuple
import json
import os
from pathlib import Path
import sys

from PySide6.QtCore import QPointF
from PySide6.QtGui import QPainterPath
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from mini_whiteboard.appearance import FROSTED, LIQUID
from mini_whiteboard.board import BoardWindow
from mini_whiteboard.document import Stroke
from mini_whiteboard.floating_tools import FloatingTools
from mini_whiteboard.geometry import Rect
from mini_whiteboard.platform import get_platform
from mini_whiteboard.snapping import SnapPreferences
from .glass_controls_review import activate_owned_board
from .glass_optics import RemoteBackground
from .glass_reel_review import take_frame


def ink(knots, width=2.1, color='#16191a'):
    """Use ordinary editable pen strokes for the entire reference drawing."""
    pts = [QPointF(x,y) for x,y in knots]
    path = QPainterPath(pts[0])
    for i,(a,b) in enumerate(zip(pts,pts[1:])):
        last, following = pts[max(0,i-1)], pts[min(i+2,len(pts)-1)]
        path.cubicTo(a+(b-last)/6, b-(following-a)/6, b)
    n = max(2, round(path.length()/1.8))
    return Stroke(tuple(path.pointAtPercent(i/n).toTuple() for i in range(n+1)),width,color=color)


def draw_example(canvas):
    # Single-line lettering as native ink. No font installation or bitmap
    # reproduction is involved in the photographed board.
    forms = {
        'S': (((13,1),(10,0),(4,2),(2,5),(3,8),(10,12),(12,15),(9,18),(4,19),(0,18)),),
        'k': (((1,18),(3,9),(5,0)),((11,7),(6,10),(3,13),(7,13),(11,18))),
        'e': (((1,14),(5,13),(9,10),(8,8),(5,8),(2,11),(1,15),(3,18),(7,18),(11,16)),),
        't': (((7,2),(5,8),(3,15),(4,18),(8,17)),((0,9),(11,8))),
        'c': (((10,9),(7,8),(3,10),(1,15),(2,18),(6,19),(10,17)),),
        'h': (((1,18),(3,10),(5,0),(4,7),(2,16),(6,10),(10,8),(10,12),(9,17),(12,18)),),
        'a': (((10,9),(6,8),(2,11),(1,16),(3,18),(7,16),(11,9),(9,16),(11,18)),),
        'f': (((1,24),(4,16),(7,4),(10,0),(13,1)),((1,11),(12,10))),
        'w': (((2,8),(1,16),(3,18),(8,10),(8,17),(10,18),(16,8)),),
        'i': (((3,9),(2,16),(3,18),(6,17)),((5,4),(5.3,3.6))),
        'd': (((10,9),(6,8),(2,12),(1,16),(3,18),(7,16),(11,8),(13,0),(10,11),(9,17),(12,18)),),
        's': (((10,9),(7,8),(3,10),(3,12),(8,14),(9,16),(6,18),(2,18)),),
    }
    objects=[]
    x=94
    for char in 'Sketch a few ideas':
        if char==' ':
            x+=14
            continue
        glyph=forms[char]
        for line in glyph:
            objects.append(ink([(x+u*1.88,97+v*1.72-(x-94)*.075) for u,v in line],1.9))
        x+=max(u for line in glyph for u,_ in line)*1.88+3.2
    objects.extend((
        ink([(67,208),(91,192),(136,171),(161,168),(169,172),(158,193),(169,196),(202,186),(239,178),(250,187),(272,186),(300,178)]),
        ink([(336,169),(360,162),(390,158),(421,162)]),ink([(415,153),(423,162),(412,167)]),
        ink([(479,142),(500,140),(522,149),(527,165),(520,183),(504,199),(481,207),(457,207),(446,197),(448,176),(462,155),(483,142)],2.2,'#176ded'),
        ink([(538,139),(552,125)]),ink([(547,153),(565,144)]),ink([(550,168),(570,170)]),
    ))
    canvas.document.commit(tuple(objects), 'Glass review sketch')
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
    bg = RemoteBackground(travel=32,frame_size=(688,520))
    board = BoardWindow('Mini Whiteboard',prefs,platform)
    manager = FloatingTools(app,prefs)
    manager.add_board(board)
    prefs.set_floating_tools(True)
    scale = bg.ratio if sys.platform=='win32' else 1
    x,y = bg.origin.toTuple()
    bounds = Rect(*(round(v*scale) for v in (x+28,y+134,634,280)))
    report = {'board_pid':os.getpid(),'background_pid':bg.pid,'finishes':{},
              'board_bounds':astuple(bounds),'frame_size':bg.frame_size,'display_scale':bg.ratio}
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
