"""Disposable second process for the opt-in native clipboard checks."""
import json
import hashlib
import sys
from PySide6.QtCore import QTimer
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication
from mini_whiteboard.settings import CLIPBOARD_MIME

app = QApplication([])
clipboard = app.clipboard()
if '--publish' in sys.argv:
    image = QImage(240, 120, QImage.Format.Format_RGB32)
    image.fill(QColor('#3179b5'))
    clipboard.setImage(image)
    print(json.dumps({'published': True}), flush=True)
    QTimer.singleShot(15000, app.quit)
    app.exec()
else:
    image = clipboard.image()
    mime = clipboard.mimeData()
    result = {'image': not image.isNull(), 'size': [image.width(), image.height()],
              'editable': mime.hasFormat(CLIPBOARD_MIME), 'payload_bytes': mime.data(CLIPBOARD_MIME).size()}
    if '--pixel-hash' in sys.argv and not image.isNull():
        rgba = image.convertToFormat(QImage.Format.Format_RGBA8888_Premultiplied)
        result['sha256'] = hashlib.sha256(rgba.constBits()).hexdigest()
    print(json.dumps(result), flush=True)
