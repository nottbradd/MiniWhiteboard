"""Check screenshot, export and clipboard pixels on a native review desktop."""
from dataclasses import replace
import argparse
import hashlib
import json
from pathlib import Path
import sys

from PySide6.QtCore import QElapsedTimer, QProcess, QRect
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from mini_whiteboard.appearance import DisplayPolicy, LIQUID, OPAQUE, THEMES
from mini_whiteboard.app import WhiteboardApplication
from mini_whiteboard.clipboard import mime_data, rendered_image
from mini_whiteboard.geometry import Rect
from mini_whiteboard.images import decoded
from mini_whiteboard.platform import get_platform
from mini_whiteboard.snapping import SnapPreferences
from tests.fake_platform import FakeHotkeys
from .glass_optics import RemoteBackground, photograph


def clipboard_round_trip(app, objects, flattened):
    app.clipboard().setMimeData(mime_data(objects, 'review'))
    reader = QProcess()
    reader.start(sys.executable, ['-m', 'scripts.clipboard_probe', '--pixel-hash'])
    elapsed = QElapsedTimer()
    elapsed.start()
    while reader.state() != QProcess.ProcessState.NotRunning and elapsed.elapsed() < 10000:
        QTest.qWait(20)  # Service the pasteboard owner's data requests.
    if reader.state() != QProcess.ProcessState.NotRunning:
        reader.kill()
        reader.waitForFinished(2000)
        raise RuntimeError('The clipboard reader timed out')
    if reader.exitCode() != 0:
        raise RuntimeError(bytes(reader.readAllStandardError()).decode(errors='replace'))
    observed = json.loads(bytes(reader.readAllStandardOutput()))
    rgba = flattened.convertToFormat(QImage.Format.Format_RGBA8888_Premultiplied)
    return (observed.get('sha256') == hashlib.sha256(rgba.constBits()).hexdigest()
            and observed['size'] == [rgba.width(), rgba.height()])


def check(folder, *, native_clipboard=False):
    folder.mkdir(parents=True, exist_ok=True)
    app = QApplication([])
    bg = RemoteBackground()
    prefs = SnapPreferences()
    services = replace(get_platform(), hotkey_factory=FakeHotkeys)
    controller = WhiteboardApplication(app, prefs, platform=services)
    controller.tray.hide()
    checks = {}
    original_policy = services.desktop.display_policy
    try:
        scale = bg.ratio
        x, y = bg.origin.toTuple()
        units = scale if sys.platform == 'win32' else 1
        region = Rect(*(round(v*units) for v in (x + 68, y + 68, 420, 220)))

        def frame():
            if sys.platform == 'darwin':
                # The camera is part of the review. The material never reads a
                # screen image. WindowServer captures use desktop points.
                path = folder / 'desktop-readback.png'
                photograph(bg, path, QRect(region.x, region.y, region.width, region.height), settle_ms=250)
                image = QImage(str(path))
            else:
                from mini_whiteboard.platform.windows import native
                QTest.qWait(160)
                image = native.capture_rect(region)
            return image.convertToFormat(QImage.Format.Format_RGB32)

        bg.palette_name, bg.phase = 'busy', 0
        bg.update()
        original = frame()
        original.save(str(folder / 'original.png'))
        controller.create_screenshot_board(region, original)
        image_board = controller.boards[-1]
        objects = image_board.canvas.document.objects
        checks['stored source pixels'] = decoded(objects[0].png).convertToFormat(original.format()) == original
        flattened = rendered_image(objects)
        if scale == 1:
            source_pixels = flattened.copy(2, 2, original.width(), original.height())
            checks['entire screenshot in artwork export'] = source_pixels.convertToFormat(original.format()) == original

        bg.palette_name, bg.phase = 'reel', 12
        bg.update()
        interior = original.rect().adjusted(14, 14, -14, -14)
        for theme in THEMES:
            prefs.set_theme(theme)
            slug = theme.lower().split()[0]
            frame().save(str(folder / f'{slug}-controls.png'))
            controller.capture.chrome_suspended.emit(True)
            output = frame()
            output.save(str(folder / f'{slug}-capture.png'))
            checks[f'{theme} clean desktop capture'] = output.copy(interior) == original.copy(interior)
            checks[f'{theme} artwork and clipboard pixels'] = (
                rendered_image(objects) == flattened and mime_data(objects, 'review').imageData() == flattened
            )
            if native_clipboard:
                checks[f'{theme} native pasteboard pixels'] = clipboard_round_trip(app, objects, flattened)
            checks[f'{theme} screenshot body has no material host'] = not image_board.native_glass
            controller.capture.chrome_suspended.emit(False)
        board = controller.create_board(region)
        prefs.set_theme(LIQUID)
        checks['normal board has reported finish'] = (board.native_glass or OPAQUE) == services.desktop.available_finish(
            LIQUID, board.display_policy, board.screen()
        )
        image_board.minimize_to_tray()
        controller.toggle_visibility()
        checks['Hide All hides the board'] = not board.isVisible()
        if sys.platform == 'win32':
            checks['Hide All releases native host'] = not getattr(board, '_backdrop', None)
        controller.toggle_visibility()
        checks['Restore All restores eligible boards only'] = board.isVisible() and not image_board.isVisible()
        recover_to = board.native_glass or 'Opaque'
        services.desktop.display_policy = lambda: DisplayPolicy(transparency=False, motion=False, high_contrast=True)
        board.refresh_appearance()
        checks['opaque policy keeps saved Liquid'] = not board.native_glass and prefs.theme == LIQUID
        services.desktop.display_policy = original_policy
        board.refresh_appearance()
        checks['appearance recovers on the open board'] = (board.native_glass or 'Opaque') == recover_to
    finally:
        services.desktop.display_policy = original_policy
        controller.cleanup()
        bg.close()
        app.processEvents()
        (folder / 'content.json').write_text(json.dumps(checks, indent=2), encoding='utf-8')
    if not all(checks.values()):
        raise RuntimeError(str([name for name, passed in checks.items() if not passed]))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('--native-clipboard', action='store_true', help='Use only on a disposable desktop. Replaces its clipboard.')
    args = parser.parse_args()
    check(args.output, native_clipboard=args.native_clipboard)
