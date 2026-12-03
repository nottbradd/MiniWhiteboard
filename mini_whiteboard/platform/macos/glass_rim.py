"""A narrow band of live AppKit glass samples below the Qt artwork."""

# The native lens supplies displacement. Its sampling band and the opacity of
# the clear field are independent of the Qt rim highlight.
BOARD_BAND = (.35, 3.5)
BOARD_SAMPLES = ((1.5, .95, (.97, .86, .71, .42)),
                 (-4.5, .62, (.75, .85, .99, .43)))
# The clear base is only lightly present at the edge. The two corner lenses
# supply the bend independently, so the straight sides need no heavy bevel.
FIELD_BANDS = ((5.5, .055), (3.25, .12), (1.6, .24))
SAMPLE_REACH = 1.4
LENS_RADIUS_FACTOR = 2.2

def rounded_band(size, inset, start, end, radius):
    """Even-odd mask in view coordinates, concentric with the board's circular arc."""
    import Quartz

    width, height = size
    path = Quartz.CGPathCreateMutable()
    for depth in (start, end):
        if min(width, height) <= 2 * depth:
            break
        rect = ((depth-inset, depth-inset), (width-2*depth, height-2*depth))
        r = max(0, radius-depth)
        outline = Quartz.CGPathCreateWithRoundedRect(rect, r, r, None)
        Quartz.CGPathAddPath(path, None, outline)
    return path


def corner_lenses(size, inset, radius):
    """Local distortions of the live AppKit sample underneath the artwork."""
    import Quartz

    width, height = size
    offset = radius - inset
    lenses = []
    for x in (offset, width - offset):
        for y in (offset, height - offset):
            lens = Quartz.CIFilter.filterWithName_('CIBumpDistortion')
            if lens is None:
                raise RuntimeError('Core Image corner lens unavailable')
            lens.setDefaults()
            lens.setValue_forKey_(Quartz.CIVector.vectorWithX_Y_(x, y), 'inputCenter')
            lens.setValue_forKey_(radius * LENS_RADIUS_FACTOR, 'inputRadius')
            lens.setValue_forKey_(1.0, 'inputScale')
            lenses.append(lens)
    return lenses


class GlassRim:
    def __init__(self, parent, base, *, compact=False):
        import AppKit
        import Quartz

        # Inset moves the native sampling edge. Both board samples share one
        # rounded band in window coordinates, so their colours overlap on a
        # still field and separate where a bright line moves under the rim.
        if compact:
            self.start, self.width = 0.9, 2.4
            layers = ((0.9, 0.14, (0.20, 0.60, 0.80, 0.52)),)
        else:
            self.start, self.width = BOARD_BAND
            layers = BOARD_SAMPLES

        self.samples = []
        self.base = base
        self.field_mask = None
        self.edge_bands = []
        self.key = None
        below = base
        try:
            if not compact:
                # The board transmits the desktop through its centre. Retain a
                # small contribution from AppKit's clear material there, then
                # increase it toward the rim. Controls have their own backing.
                self.field_mask = Quartz.CALayer.layer()
                self.field_mask.setBackgroundColor_(Quartz.CGColorCreateGenericGray(1, .09))
                for depth, opacity in FIELD_BANDS:
                    band = Quartz.CAShapeLayer.layer()
                    band.setFillRule_(Quartz.kCAFillRuleEvenOdd)
                    band.setOpacity_(opacity)
                    self.field_mask.addSublayer_(band)
                    self.edge_bands.append((depth, band))
                base.layer().setMask_(self.field_mask)
            for inset, opacity, tint in layers:
                view = AppKit.NSGlassEffectView.alloc().initWithFrame_(base.frame())
                view.setStyle_(AppKit.NSGlassEffectViewStyleClear)
                view.setAppearance_(base.appearance())
                view.setTintColor_(AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(*tint))
                view.setAlphaValue_(opacity)
                view.setWantsLayer_(True)
                mask = Quartz.CAShapeLayer.layer()
                mask.setFillRule_(Quartz.kCAFillRuleEvenOdd)
                view.layer().setMask_(mask)
                if not compact:
                    # Neutral straight edges retain AppKit's own highlight.
                    # Feather the extra native colour samples into the four bends.
                    corners = Quartz.CALayer.layer()
                    for _ in range(4):
                        fade = Quartz.CAGradientLayer.layer()
                        fade.setType_(Quartz.kCAGradientLayerRadial)
                        fade.setStartPoint_((.5,.5))
                        fade.setEndPoint_((1,1))
                        fade.setColors_([Quartz.CGColorCreateGenericGray(1, 1),
                                         Quartz.CGColorCreateGenericGray(1, 1),
                                         Quartz.CGColorCreateGenericGray(1, 0)])
                        fade.setLocations_([0, .65, 1])
                        corners.addSublayer_(fade)
                    mask.setMask_(corners)
                self.samples.append((view, mask, inset))
                parent.addSubview_positioned_relativeTo_(view, AppKit.NSWindowAbove, below)
                below = view
        except Exception:
            self.close()
            raise

    def resize(self, frame, radius):
        import Quartz

        x, y = frame.origin.x, frame.origin.y
        width, height = frame.size.width, frame.size.height
        key = (x, y, width, height, radius)
        if key == self.key:
            return
        too_small = min(width, height) <= 2 * (self.start + self.width) or radius < 5
        Quartz.CATransaction.begin()
        try:
            Quartz.CATransaction.setDisableActions_(True)
            if self.field_mask is not None:
                self.field_mask.setFrame_(self.base.bounds())
                for depth, band in self.edge_bands:
                    band.setFrame_(self.field_mask.bounds())
                    band.setPath_(rounded_band((width,height), 0, 0, depth, radius))
            for view, mask, inset in self.samples:
                view.setHidden_(too_small)
                if too_small:
                    continue
                view.setFrame_(((x + inset, y + inset), (width - 2 * inset, height - 2 * inset)))
                view.setCornerRadius_(max(0, radius - inset))
                mask.setFrame_(view.bounds())
                mask.setPath_(rounded_band((width,height), inset, self.start,
                                           self.start + self.width, radius))
                corners = mask.mask()
                if corners is not None:
                    corners.setFrame_(mask.bounds())
                    reach = radius * SAMPLE_REACH
                    centres = [(cx-inset, cy-inset) for cx in (radius/2,width-radius/2)
                               for cy in (radius/2,height-radius/2)]
                    for fade,(cx,cy) in zip(corners.sublayers(),centres):
                        fade.setFrame_(((cx-reach,cy-reach),(2*reach,2*reach)))
                    # Build immutable filter inputs when the paper changes
                    # size. Core Animation evaluates them as the desktop moves.
                    bounds = view.bounds().size
                    view.layer().setFilters_(corner_lenses((bounds.width, bounds.height), inset, radius))
            self.key = key
        finally:
            Quartz.CATransaction.commit()

    def close(self):
        if self.field_mask is not None:
            self.base.layer().setMask_(None)
            self.field_mask = None
            self.edge_bands.clear()
        for view, _mask, _inset in reversed(self.samples):
            view.removeFromSuperview()
        self.samples.clear()
        self.key = None
