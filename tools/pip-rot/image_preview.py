"""A nonactivating image preview that leaves keyboard navigation in the tree."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QImageReader, QPixmap
from PySide6.QtWidgets import QDialog, QLabel, QPushButton, QVBoxLayout

from image_description import ImageDescription

IMAGE_SUFFIXES = frozenset('.png .jpg .jpeg .bmp .gif .webp .tif .tiff .ico'.split())


class ImagePreview(QDialog):
    closed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent, Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.label = QLabel()
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.label.setMinimumSize(1, 1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.label, 1)
        self.caption = QLabel()
        self.caption.setTextFormat(Qt.TextFormat.PlainText)
        self.caption.setWordWrap(True)
        self.caption.setContentsMargins(10, 6, 10, 8)
        layout.addWidget(self.caption)
        self.description = ImageDescription(self)
        self.description.changed.connect(self.caption.setText)
        self.regenerate = QPushButton('Regenerate · ⌘⇧I')
        self.regenerate.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.regenerate.clicked.connect(self.regenerate_description)
        layout.addWidget(self.regenerate)
        self.pixmap = QPixmap()
        self.resize(800, 600)

    def load(self, path):
        reader = QImageReader(str(path))
        reader.setAutoTransform(True)
        size = reader.size()
        if size.isValid() and max(size.width(), size.height()) > 2000:
            reader.setScaledSize(size.scaled(2000, 2000, Qt.AspectRatioMode.KeepAspectRatio))
        image = reader.read()
        if image.isNull():
            raise ValueError(f'Could not preview {path.name}: {reader.errorString()}')
        self.pixmap = QPixmap.fromImage(image)
        self.description.describe(image)
        self.setWindowTitle(f'{path.name} — Pip Rot Preview')
        self.fit_image()
        parent = self.parentWidget()
        keep_focus = parent is not None and parent.isActiveWindow()
        if not self.isVisible():
            self.show()
        if keep_focus:
            parent.activateWindow()

    def regenerate_description(self):
        if not self.pixmap.isNull():
            self.description.describe(self.pixmap.toImage(), force=True)

    def fit_image(self):
        if not self.pixmap.isNull():
            self.label.setPixmap(self.pixmap.scaled(
                self.label.size(), Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit_image()

    def closeEvent(self, event):
        self.description.cancel()
        super().closeEvent(event)
        self.closed.emit()
