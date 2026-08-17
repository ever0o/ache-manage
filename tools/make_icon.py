# -*- coding: utf-8 -*-
"""生成应用图标 app/assets/icon.ico（256x256 PNG 封装为 ICO）。"""
import os
import struct
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QBuffer, QByteArray, QRect, Qt  # noqa: E402
from PySide6.QtGui import QColor, QImage, QPainter, QPen  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

SIZE = 256
TARGET = Path(__file__).parent.parent / "app" / "assets" / "icon.ico"


def draw_logo() -> QImage:
    image = QImage(SIZE, SIZE, QImage.Format_ARGB32)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing)

    # 圆角方形底
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor("#1e88e5"))
    painter.drawRoundedRect(8, 8, SIZE - 16, SIZE - 16, 48, 48)

    # 泳道示意：三条白色横条
    painter.setBrush(QColor(255, 255, 255, 230))
    for i, w in enumerate((150, 110, 130)):
        y = 64 + i * 48
        painter.drawRoundedRect(48, y, w, 28, 14, 14)

    painter.end()
    return image


def to_png_bytes(image: QImage) -> bytes:
    buf = QByteArray()
    qbuf = QBuffer(buf)
    qbuf.open(QBuffer.WriteOnly)
    image.save(qbuf, "PNG")
    qbuf.close()
    return bytes(buf)


def main() -> None:
    QApplication([])
    png = to_png_bytes(draw_logo())
    header = struct.pack("<HHH", 0, 1, 1)
    entry = struct.pack("<BBBBHHII", 0, 0, 0, 0, 1, 32, len(png), 22)
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    TARGET.write_bytes(header + entry + png)
    print(f"icon written: {TARGET} ({TARGET.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
