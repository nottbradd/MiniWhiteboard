"""Theme-aware window actions with symmetric vector icons, independent of fonts."""
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QToolButton
from .chrome import ChromeSample
from .settings import CONTROL_HIT_PADDING


class WindowControl(QToolButton):
    def __init__(self, board, *, delete=False):
        super().__init__(board)
        self.board, self.delete = board, delete
        self.chrome_sample = ChromeSample()
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.setAccessibleName('Delete whiteboard' if delete else 'Minimise whiteboard')
        self.setToolTip('Delete this whiteboard and its contents' if delete else
                        f'Minimise this whiteboard to the {board.platform.shortcuts.status_location}')

    def enterEvent(self, event):
        super().enterEvent(event)
        self.update()

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        hover, pressed = self.underMouse(), self.isDown()
        pad = CONTROL_HIT_PADDING
        rect = QRectF(self.rect()).adjusted(pad, pad, -pad, -pad)
        policy = self.board.display_policy
        screenshot = self.board.screenshot_surface
        if screenshot:
            self.chrome_sample.prepare(self, rect, 6)
        light_ink = screenshot and (self.chrome_sample.dark or self.chrome_sample.image is None)
        ink = QColor('#f9fafb' if light_ink else '#151921')
        keyline = QColor('#18212b' if light_ink else '#ffffff')
        if hover or pressed:
            if self.delete:
                wash = QColor(210, 53, 64, 80 if pressed else 42)
            else:
                wash = QColor(92, 107, 122, 73 if pressed else 39)
            if policy.high_contrast:
                wash = QColor('#20242b')
                ink, keyline = QColor('white'), QColor('#20242b')
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(wash)
            painter.drawRoundedRect(rect, 7, 7)
        if self.hasFocus():
            painter.setBrush(Qt.BrushStyle.NoBrush)
            focus = rect.adjusted(1.4, 1.4, -1.4, -1.4)
            for color, width in ((QColor('white'), 3.4), (QColor('#154a83'), 1.8)):
                painter.setPen(QPen(color, width))
                painter.drawRoundedRect(focus, 6, 6)
        centre = QPointF(self.width()/2, self.height()/2)
        glyph = QPainterPath()
        if self.delete:
            for sign in (-1, 1):
                glyph.moveTo(centre + QPointF(-4.5, sign*4.5))
                glyph.lineTo(centre + QPointF(4.5, -sign*4.5))
        else:
            glyph.moveTo(centre + QPointF(-5.6, 0))
            glyph.lineTo(centre + QPointF(5.6, 0))
        # The narrow opposite-tone stroke belongs to the glyph itself. It
        # preserves the silhouette even when a dark window moves underneath.
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if screenshot or self.board.native_glass:
            keyline.setAlpha(222)
            painter.strokePath(glyph, QPen(keyline, 3.45, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.strokePath(glyph, QPen(ink, 1.75, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
