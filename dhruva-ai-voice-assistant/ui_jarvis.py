import sys

from PyQt5.QtCore import QSettings, Qt, QTimer
from PyQt5.QtGui import QColor, QPainter
from PyQt5.QtWidgets import QApplication, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QTextBrowser, QVBoxLayout, QWidget


class DhruvaUI(QWidget):
    """The single persistent conversation overlay."""

    def __init__(self):
        super().__init__()
        self.settings = QSettings("DHRUVA", "DHRUVA AI")
        self._drag_offset = None
        self._resize_origin = None
        self._resize_size = None
        self._font_size = self.settings.value("overlay/font_size", 16, type=int)
        self._opacity = self.settings.value("overlay/opacity", 0.75, type=float)
        self._manual_hidden = self.settings.value("overlay/manual_hidden", False, type=bool)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setMinimumSize(360, 230)
        self.setMaximumSize(760, 620)
        self.resize(self.settings.value("overlay/width", 450, type=int), self.settings.value("overlay/height", 280, type=int))
        self.setWindowOpacity(max(0.3, min(1.0, self._opacity)))

        title = QLabel("DHRUVA AI")
        title.setObjectName("title")
        self.status = QLabel("Ready")
        self.status.setObjectName("status")
        self.user_text = QLabel("Waiting for your next command")
        self.user_text.setWordWrap(True)
        self.user_text.setObjectName("userText")
        self.assistant_text = QTextBrowser()
        self.assistant_text.setReadOnly(True)
        self.assistant_text.setOpenExternalLinks(False)
        self.assistant_text.setPlaceholderText("DHRUVA response")
        self.assistant_text.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

        collapse = QPushButton("-")
        collapse.setToolTip("Collapse overlay")
        collapse.clicked.connect(self.collapse_to_mic)
        close = QPushButton("x")
        close.setToolTip("Hide overlay")
        close.clicked.connect(self.hide_overlay)
        controls = QHBoxLayout()
        controls.addWidget(title)
        controls.addStretch()
        controls.addWidget(collapse)
        controls.addWidget(close)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 18)
        layout.setSpacing(7)
        layout.addLayout(controls)
        layout.addWidget(self.status)
        layout.addWidget(QLabel("YOU"))
        layout.addWidget(self.user_text)
        layout.addWidget(QLabel("DHRUVA"))
        layout.addWidget(self.assistant_text, 1)
        self._apply_style()

        self._auto_hide_timer = QTimer(self)
        self._auto_hide_timer.setSingleShot(True)
        self._auto_hide_timer.timeout.connect(self._fade_and_hide)
        self._state = "idle"
        self.restore_position()
        if self.settings.value("overlay/click_through", False, type=bool):
            self.set_click_through(True)

    def _apply_style(self):
        self.setStyleSheet("""
            QWidget { color: #e8f1f7; font-family: 'Segoe UI'; }
            QLabel#title { color: #55e6ff; font-size: 18px; font-weight: 700; }
            QLabel#status { color: #8ce8bc; font-size: 13px; }
            QLabel { font-size: 11px; color: #8ea7b5; }
            QLabel#userText { color: #f2f8fb; font-size: %dpx; }
            QTextBrowser { background: transparent; border: 0; color: #f2f8fb; font-size: %dpx; }
            QPushButton { background: transparent; border: 0; color: #9eb4c0; font-size: 17px; padding: 0 5px; }
            QPushButton:hover { color: #55e6ff; }
        """ % (self._font_size, self._font_size))

    def restore_position(self):
        position = self.settings.value("overlay/position")
        if position:
            self.move(position)
        else:
            screen = QApplication.primaryScreen().availableGeometry()
            self.move(screen.right() - self.width() - 24, screen.bottom() - self.height() - 80)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setBrush(QColor(8, 20, 28, 220))
        painter.setPen(QColor(45, 108, 125, 210))
        painter.drawRoundedRect(0, 0, self.width() - 1, self.height() - 1, 14, 14)

    def update_status(self, text):
        self.status.setText(str(text))
        self.reset_auto_hide_timer()

    def update_user_text(self, text):
        self.user_text.setText(str(text))
        if not self._manual_hidden:
            self.show_overlay()
        self.reset_auto_hide_timer()

    def update_assistant_text(self, text):
        self.assistant_text.setPlainText(str(text))
        if not self._manual_hidden:
            self.show_overlay()
        self.reset_auto_hide_timer()

    def set_state(self, state):
        self._state = str(state).lower()
        if self._state == "idle":
            self.hide_overlay()
            return
        labels = {"listening": "Listening...", "processing": "Thinking...", "speaking": "Speaking...", "error": "Something went wrong", "idle": "Ready"}
        self.status.setText(labels.get(self._state, self._state.title()))
        if not self._manual_hidden:
            self.show_overlay()
        self.reset_auto_hide_timer()

    def show_overlay(self, force=False):
        if self._manual_hidden and not force:
            return
        if force:
            self._manual_hidden = False
            self.settings.setValue("overlay/manual_hidden", False)
        self.setWindowOpacity(max(0.3, min(1.0, self._opacity)))
        self.show()
        self.raise_()

    def hide_overlay(self, manual=False):
        self._auto_hide_timer.stop()
        if manual:
            self._manual_hidden = True
            self.settings.setValue("overlay/manual_hidden", True)
        self.hide()

    def hide_for_command(self):
        self.hide_overlay(manual=True)

    def show_for_command(self):
        self.show_overlay(force=True)

    def collapse_to_mic(self):
        self.hide_overlay()

    def reset_auto_hide_timer(self):
        self._auto_hide_timer.stop()
        if self._state in ("idle", "speaking"):
            seconds = self.settings.value("overlay/auto_hide_seconds", 8, type=int)
            self._auto_hide_timer.start(max(1, seconds) * 1000)

    def _fade_and_hide(self):
        if self._state in ("idle", "speaking"):
            self.hide_overlay()

    def set_opacity(self, opacity):
        self._opacity = max(0.3, min(1.0, float(opacity)))
        self.settings.setValue("overlay/opacity", self._opacity)
        self.setWindowOpacity(self._opacity)

    def set_font_size(self, size):
        self._font_size = max(11, min(28, int(size)))
        self.settings.setValue("overlay/font_size", self._font_size)
        self._apply_style()

    def adjust_opacity(self, direction):
        self.set_opacity(self._opacity + (0.1 if direction == "up" else -0.1))

    def adjust_font_size(self, direction):
        self.set_font_size(self._font_size + (2 if direction == "up" else -2))

    def set_click_through(self, enabled):
        enabled = bool(enabled)
        self.settings.setValue("overlay/click_through", enabled)
        flags = Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
        if enabled:
            flags |= Qt.WindowTransparentForInput
        self.setWindowFlags(flags)
        self.show_overlay()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            if event.pos().x() >= self.width() - 24 and event.pos().y() >= self.height() - 24:
                self._resize_origin = event.globalPos()
                self._resize_size = self.size()
            else:
                self._drag_offset = event.globalPos() - self.frameGeometry().topLeft()
            self.reset_auto_hide_timer()

    def mouseMoveEvent(self, event):
        if self._resize_origin is not None:
            delta = event.globalPos() - self._resize_origin
            self.resize(self._resize_size.width() + delta.x(), self._resize_size.height() + delta.y())
        elif self._drag_offset is not None and event.buttons() & Qt.LeftButton:
            self.move(event.globalPos() - self._drag_offset)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            if self._resize_origin is not None:
                self.settings.setValue("overlay/width", self.width())
                self.settings.setValue("overlay/height", self.height())
            elif self._drag_offset is not None:
                self.settings.setValue("overlay/position", self.pos())
            self._resize_origin = None
            self._resize_size = None
            self._drag_offset = None

    def closeEvent(self, event):
        self.hide_overlay()
        event.ignore()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = DhruvaUI()
    window.show_overlay()
    sys.exit(app.exec_())
