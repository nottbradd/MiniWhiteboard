"""Measure candidate sampling regions with native AppKit views on a disposable Mac."""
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

def configure(board, kind, radius, band):
    import AppKit
    import Quartz
    lens=board._glass_rim
    _,effect,parent=board._visual_effect
    if kind=='plain':return
    for view,mask,inset in lens.samples:
        if kind.startswith('round'):
            r=radius*float(kind.split('-')[1])
            view.setCornerRadius_(max(0,r-inset))
        elif kind.startswith('regular'):
            view.setStyle_(AppKit.NSGlassEffectViewStyleRegular)
        elif kind.startswith('bend'):
            style,reach,sampling,centre = kind.split('-')
            if style=='bendRegular' or (style=='bendFirst' and inset>0) or (style=='bendSecond' and inset<0):
                view.setStyle_(AppKit.NSGlassEffectViewStyleRegular)
            rect = view.bounds().size
            radius_sample = radius*float(sampling)
            filters = []
            for cx in (radius*float(centre)-inset, rect.width-radius*float(centre)+inset):
                for cy in (radius*float(centre)-inset, rect.height-radius*float(centre)+inset):
                    f=Quartz.CIFilter.filterWithName_('CIBumpDistortion')
                    f.setDefaults()
                    f.setValue_forKey_(Quartz.CIVector.vectorWithX_Y_(cx,cy),'inputCenter')
                    f.setValue_forKey_(radius_sample,'inputRadius')
                    f.setValue_forKey_(1.0,'inputScale')
                    filters.append(f)
            view.layer().setFilters_(filters)
            corners=mask.mask()
            extent=radius*float(reach)
            for fade,(cx,cy) in zip(corners.sublayers(),[(cx-inset,cy-inset) for cx in (radius/2,BOARD_W-radius/2) for cy in (radius/2,BOARD_H-radius/2)]):
                fade.setFrame_(((cx-extent,cy-extent),(2*extent,2*extent)))
        elif kind.startswith('filter'):
            filter_name,strength=kind.split('-')[1:]
            f=Quartz.CIFilter.filterWithName_(filter_name)
            f.setDefaults()
            # Core Image coordinates belong to the effect view.
            f.setValue_forKey_(Quartz.CIVector.vectorWithX_Y_(BOARD_W-radius-inset,radius-inset),'inputCenter')
            f.setValue_forKey_(radius*1.65,'inputRadius')
            f.setValue_forKey_(float(strength),'inputScale')
            view.layer().setFilters_([f])
        elif kind.startswith('lens'):
            k=float(kind.split('-')[1])
            view.setHidden_(True)
            # An actual clear glass disc shares the outer board's corner arc.
            # Mask in board coordinates so the glass never escapes the paper.
            r=radius*k
            mount=AppKit.NSGlassEffectView.alloc().initWithFrame_(((0,0),(2*r,2*r)))
            mount.setStyle_(AppKit.NSGlassEffectViewStyleClear)
            mount.setAppearance_(effect.appearance())
            mount.setTintColor_(view.tintColor())
            mount.setAlphaValue_(view.alphaValue())
            mount.setWantsLayer_(True)
            mount.setCornerRadius_(r)
            ox,oy=BOARD_W-radius-r+inset,radius-r+inset
            mount.setFrameOrigin_((ox,oy))
            clip=Quartz.CAShapeLayer.layer()
            clip.setFrame_(mount.bounds())
            clip.setFillRule_(Quartz.kCAFillRuleEvenOdd)
            path=rim.rounded_band((BOARD_W,BOARD_H),0,band[0],sum(band),radius)
            move=Quartz.CGAffineTransformMakeTranslation(-ox,-oy)
            clip.setPath_(Quartz.CGPathCreateCopyByTransformingPath(path,move))
            mount.layer().setMask_(clip)
            parent.addSubview_positioned_relativeTo_(mount,AppKit.NSWindowAbove,view)
            board._study_views.append(mount)

def main(out):
    out.mkdir(parents=True,exist_ok=True)
    app=QApplication([]);app.setQuitOnLastWindowClosed(False)
    bg=RemoteBackground();prefs=SnapPreferences();board=BoardWindow('Mini Whiteboard',prefs)
    x,y=bg.origin.toTuple()
    old=((2.8,.94,(.99,.49,.015,.87)),(-3.2,.52,(.03,.42,.88,.91)))
    silver=((2.8,.95,(.87,.86,.84,.5)),(-3.2,.55,(.83,.85,.90,.51)))
    warm=((2.8,1,(.94,.76,.50,.59)),(-3.2,.53,(.60,.76,.91,.57)))
    low=((1.5,.95,(.97,.86,.71,.42)),(-4.5,.62,(.75,.85,.99,.43)))
    crystal=((.2,1,(1,1,1,0)),(-4,.55,(1,1,1,0)))
    soft=((5,.12),(3,.35),(1.4,.7))
    deep=((9,.16),(6,.38),(3.4,.84))
    variants=[('uncovered',36.6,None,(),(),'')]
    thin=((2.0,.11),(1.1,.35))
    gentle=((1.5,.72,(.97,.86,.71,.30)),(-4.5,.42,(.75,.85,.99,.30)))
    clear=((1.5,.95,(1,1,1,0)),(-4.5,.62,(.79,.87,.99,.37)))
    for name,depth in (('soft',soft),('deep',deep)):
        for width in (2.5,3.5,4.5):
            for start in (.35,1.2):
                variants.append((f'{name}-w{width}-s{start}',36.6,(start,width),low,depth,'bend-1.4-2.2-1'))
    for name in ('Regular','First','Second'):
        for width in (2.5,3.5,4.5):
            variants.append((f'{name}-{width}',36.6,(.35,width),low,soft,f'bend{name}-1.4-2.2-1'))
    for start in (1.9,2.6,3.4):
        variants.append((f'inset-{start}',36.6,(start,3.0),low,soft,'bend-1.4-2.2-1'))
    rows={}
    try:
        for name,radius,band,layers,depth,kind in variants:
            board._study_views=[]
            if band:
                prefs.set_theme('White')
                rim.BOARD_BAND,rim.BOARD_SAMPLES,rim.FIELD_BANDS=band,layers,depth
                board.corner_radius=lambda:radius
                prefs.set_theme(LIQUID)
                if not board.isVisible():board.place(Rect(x+LEFT,y+TOP,BOARD_W,BOARD_H))
                QTest.qWait(130)
                try: configure(board,kind,radius,band)
                except Exception as error:
                    print(name,repr(error),flush=True)
                    rows[name]={'error':str(error)}
                    continue
                QTest.qWait(110)
                assert board.native_glass==LIQUID
            rows[name]={}
            for palette in ('light','reel'):
                bg.palette_name=palette
                for phase in (None,0,12):
                    bg.phase=phase;bg.update()
                    photograph(bg,out/f"{palette}-{name}-{'bare' if phase is None else phase}.png",settle_ms=85)
                rows[name][palette]=[]
                for phase in (0,12):
                    m=measure(out,name,palette,phase)
                    src=measure(out,'uncovered',palette,phase)
                    basis=dict(src['rim_samples'])
                    delta=max(abs(v-basis[x]) for x,v in m['rim_samples'] if x in basis)
                    rows[name][palette].append({'bend':round(delta,2),'centre':m['centre'],'split':channel_separation(out,name,phase,palette)})
            with Image.open(out/f'reel-{name}-bare.png') as im:a=np.asarray(im.convert('RGB').resize((640,406)),dtype=float)
            corner=a[BOTTOM-42:BOTTOM,RIGHT-42:RIGHT];chroma=np.ptp(corner,axis=2)
            rows[name]['chroma']=[int(chroma.max()),round(float(chroma.mean()),2),int((chroma>18).sum())]
            rows[name]['edge_values']=[int(x) for x in a[TOP:TOP+13,280,0]]
            if band:
                bg.palette_name='paper';bg.phase=0;bg.update()
                photograph(bg,out/('pastel-'+name+'.png'),settle_ms=85)
            print(name,[v['bend'] for v in rows[name]['light']],[(v['bend'],v['split']['rim_max']) for v in rows[name]['reel']],rows[name]['chroma'],flush=True)
            for view in board._study_views:view.removeFromSuperview()
            (out/'study.json').write_text(json.dumps(rows,indent=2))
    finally:
        board.close();bg.close()
if __name__=='__main__':main(Path(sys.argv[1]))

