"""Render the approved titlebar mark to a multi-resolution Windows icon.

Build helper only: requires the existing Qt and Pillow build environment.
The application itself loads the generated ICO without Pillow.
"""
import io
import os
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PIL import Image
from PySide6 import QtCore, QtGui, QtSvg

ROOT = Path(__file__).resolve().parents[1]
NATIVE = ROOT / 'src/native'
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def render_icon():
    app = QtGui.QGuiApplication.instance() or QtGui.QGuiApplication([])
    image = QtGui.QImage(1024, 1024, QtGui.QImage.Format.Format_ARGB32)
    image.fill(QtCore.Qt.GlobalColor.transparent)
    painter = QtGui.QPainter(image)
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    painter.setPen(QtCore.Qt.PenStyle.NoPen)
    painter.setBrush(QtGui.QColor('#FFFFFF'))
    painter.drawRoundedRect(QtCore.QRectF(16, 16, 992, 992), 176, 176)
    renderer = QtSvg.QSvgRenderer(str(NATIVE / 'icons/app-panel.svg'))
    if not renderer.isValid():
        raise RuntimeError('应用图标源无效')
    renderer.render(painter, QtCore.QRectF(80, 80, 864, 864))
    painter.end()
    data = QtCore.QByteArray()
    stream = QtCore.QBuffer(data)
    stream.open(QtCore.QIODevice.OpenModeFlag.WriteOnly)
    if not image.save(stream, 'PNG'):
        raise RuntimeError('应用图标渲染失败')
    with Image.open(io.BytesIO(bytes(data))) as source:
        source.save(NATIVE / 'app.ico', sizes=[(size, size) for size in SIZES])


if __name__ == '__main__':
    render_icon()
