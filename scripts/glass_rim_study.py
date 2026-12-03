"""Native parameter study on a disposable macOS desktop, using the production board."""
import json
import sys
from pathlib import Path
import numpy as np
from PIL import Image
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from mini_whiteboard.appearance import LIQUID
from mini_whiteboard.board import BoardWindow
from mini_whiteboard.geometry import Rect
from mini_whiteboard.platform.macos import glass_rim as rim
from mini_whiteboard.snapping import SnapPreferences
from .glass_optics import RemoteBackground, LEFT, TOP, RIGHT, BOTTOM, BOARD_W, BOARD_H, photograph, measure, channel_separation

def main(out):
    out.mkdir(parents=True,exist_ok=True)
    app=QApplication([])
    app.setQuitOnLastWindowClosed(False)
    bg=RemoteBackground()
    prefs=SnapPreferences()
    board=BoardWindow('Mini Whiteboard',prefs)
    x,y=bg.origin.toTuple()
    old=((2.8,.94,(.99,.49,.015,.87)),(-3.2,.52,(.03,.42,.88,.91)))
    mist=rim.BOARD_SAMPLES
    veil=((2.8,.85,(.96,.68,.38,.65)),(-3.2,.51,(.40,.66,.92,.67)))
    balanced=((2.8,1,(.98,.65,.30,.72)),(-3.2,.56,(.45,.70,.97,.68)))
    neutral=((2.8,.90,(.87,.86,.84,.50)),(-3.2,.55,(.83,.85,.90,.51)))
    bright=((2.8,1,(1,.82,.62,.67)),(-3.2,.64,(.71,.81,1,.66)))
    clear=((2.8,.95,(1,1,1,0)),(-3.2,.52,(1,1,1,0)))
    field=((5,.12),(3,.35),(1.4,.70))
    variants=(
        ('uncovered',None,(),()),('previous',(1.4,4.1),old,((10,.2),(8,.4),(6,1))),
        ('mist',(.65,2.6),mist,field),('veil',(.6,2.8),veil,field),
        ('silver',(.45,3.4),neutral,field),('clear',(.45,3.4),clear,field),
        ('clear-wide',(.65,4.4),clear,field),('halo',(.65,3.4),bright,field),
        ('opal',(.75,3.35),balanced,field),('opal-wide',(.7,4.2),balanced,field),
        ('edge',(.55,2.35),old,field),('warm',(.65,3.3),((2.8,.94,(.99,.69,.31,.66)),),field),
        ('inner',(1.0,2.7),bright,((7,.14),(4,.38),(2,.74))),
        ('balanced-wide',(1.0,4.2),veil,((7,.15),(4,.38),(2,.7))),
    )
    rows={}
    try:
        for name,band,layers,depth in variants:
            if band:
                prefs.set_theme('White')
                rim.BOARD_BAND,rim.BOARD_SAMPLES,rim.FIELD_BANDS=band,layers,depth
                prefs.set_theme(LIQUID)
                if not board.isVisible():board.place(Rect(x+LEFT,y+TOP,BOARD_W,BOARD_H))
                QTest.qWait(250)
                assert board.native_glass==LIQUID
            rows[name]={}
            for palette in ('light','reel'):
                bg.palette_name=palette
                for phase in (None,0,12):
                    bg.phase=phase;bg.update()
                    photograph(bg,out/f"{palette}-{name}-{'bare' if phase is None else phase}.png",settle_ms=110)
                rows[name][palette]=[]
                for phase in (0,12):
                    m=measure(out,name,palette,phase)
                    src=measure(out,'uncovered',palette,phase)
                    basis=dict(src['rim_samples'])
                    delta=max(abs(v-basis[x]) for x,v in m['rim_samples'] if x in basis)
                    rows[name][palette].append({'bend':round(delta,2),'centre':m['centre'],'split':channel_separation(out,name,phase,palette)})
            with Image.open(out/f'reel-{name}-bare.png') as im:
                a=np.asarray(im.convert('RGB').resize((640,406)),dtype=float)
            corner=a[BOTTOM-42:BOTTOM,RIGHT-42:RIGHT]
            chroma=np.ptp(corner,axis=2)
            rows[name]['chroma']=[int(chroma.max()),round(float(chroma.mean()),2),int((chroma>18).sum())]
            rows[name]['edge_values']=[int(x) for x in a[TOP:TOP+13,280,0]]
            if band:
                bg.palette_name='paper';bg.phase=0;bg.update()
                photograph(bg,out/('pastel-'+name+'.png'),settle_ms=100)
            print(name,[v['bend'] for v in rows[name]['light']],[(v['bend'],v['split']['rim_max']) for v in rows[name]['reel']],rows[name]['chroma'],flush=True)
            (out/'study.json').write_text(json.dumps(rows,indent=2))
    finally:
        board.close();bg.close()
if __name__=='__main__':main(Path(sys.argv[1]))

