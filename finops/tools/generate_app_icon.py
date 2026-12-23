"""从 SVG Logo 生成 Windows 多尺寸 ICO 文件。"""
from io import BytesIO
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication


ICON_DIR = Path(__file__).resolve().parents[1] / "ui" / "icons"
SIZES = (16, 24, 32, 48, 64, 128, 256)


def generate():
    app = QApplication.instance() or QApplication([])
    del app
    renderer = QSvgRenderer(str(ICON_DIR / "app_logo.svg"))
    frames = []
    for size in SIZES:
        image = QImage(size, size, QImage.Format_ARGB32)
        image.fill(Qt.transparent)
        painter = QPainter(image)
        renderer.render(painter)
        painter.end()
        data = QByteArray()
        buffer = QBuffer(data)
        buffer.open(QIODevice.WriteOnly)
        image.save(buffer, "PNG")
        buffer.close()
        frames.append(
            Image.open(BytesIO(bytes(data))).convert("RGBA")
        )
    frames[-1].save(
        ICON_DIR / "app_logo.ico",
        format="ICO",
        sizes=[(size, size) for size in SIZES],
    )
    print("saved", ICON_DIR / "app_logo.ico")


if __name__ == "__main__":
    generate()
