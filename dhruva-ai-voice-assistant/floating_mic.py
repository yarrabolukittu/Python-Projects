from PyQt5.QtCore import QPoint, QSettings, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QCursor
from PyQt5.QtWidgets import QAction, QApplication, QMenu, QWidget


class FloatingMic(QWidget):
    activated = pyqtSignal()
    show_large_ui = pyqtSignal()
    wake_word_toggled = pyqtSignal(bool)
    click_through_toggled = pyqtSignal(bool)
    exit_requested = pyqtSignal()

    def __init__(self, inactivity_seconds=20):
        super().__init__()
        self.settings = QSettings("DHRUVA", "DHRUVA AI")
        self.setFixedSize(58, 58)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setCursor(QCursor(Qt.PointingHandCursor))
        self._drag_offset = None
        self._dragged = False
        self._state = "idle"
        self._wake_enabled = self.settings.value("wake_enabled", True, type=bool)

        self.hide_timer = QTimer(self)
        self.hide_timer.setSingleShot(True)
        self.hide_timer.timeout.connect(self.hide)
        self.inactivity_seconds = inactivity_seconds
        self.set_state("idle")
        self.restore_position()

    def restore_position(self):
        saved = self.settings.value("position")
        if saved:
            self.move(saved)
            return
        screen = QApplication.primaryScreen().availableGeometry()
        self.move(screen.right() - self.width() - 24, screen.bottom() - self.height() - 24)

    def show_and_reset_timer(self):
        self.show()
        self.raise_()
        self.reset_inactivity_timer()

    def reset_inactivity_timer(self):
        self.hide_timer.start(self.inactivity_seconds * 1000)

    def set_state(self, state):
        self._state = state
        self.setStyleSheet(
            "QWidget { background: %s; border: 2px solid %s; border-radius: 29px; }"
            % (self._background_color(), self._border_color())
        )
        self.setToolTip("RADHIMAA: %s" % state.title())
        self.update()

    def _background_color(self):
        return {"idle": "#17212b", "listening": "#164e63", "processing": "#3f3f46", "speaking": "#14532d", "error": "#7f1d1d"}.get(self._state, "#17212b")

    def _border_color(self):
        return {"idle": "#38bdf8", "listening": "#22d3ee", "processing": "#facc15", "speaking": "#4ade80", "error": "#f87171"}.get(self._state, "#38bdf8")

    def paintEvent(self, event):
        from PyQt5.QtGui import QPainter, QFont, QColor
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QColor("white"))
        painter.setFont(QFont("Segoe UI Emoji", 23))
        painter.drawText(self.rect(), Qt.AlignCenter, "🎤")
        if self._state in ("listening", "processing", "speaking"):
            painter.setPen(QColor(self._border_color()))
            painter.drawEllipse(3, 3, self.width() - 6, self.height() - 6)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._drag_offset = event.globalPos() - self.frameGeometry().topLeft()
            self._dragged = False
            self.reset_inactivity_timer()
        elif event.button() == Qt.RightButton:
            self.show_menu(event.globalPos())

    def mouseMoveEvent(self, event):
        if self._drag_offset is not None and event.buttons() & Qt.LeftButton:
            if (event.globalPos() - (self.pos() + self._drag_offset)).manhattanLength() > 4:
                self._dragged = True
            self.move(event.globalPos() - self._drag_offset)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            if self._dragged:
                self.settings.setValue("position", self.pos())
            else:
                self.activated.emit()
            self._drag_offset = None
            self.reset_inactivity_timer()

    def show_menu(self, position):
        menu = QMenu(self)
        show_action = QAction("Show RADHIMAA window", menu)
        show_action.triggered.connect(self.show_large_ui)
        menu.addAction(show_action)
        wake_action = QAction("Enable wake word", menu)
        wake_action.setCheckable(True)
        wake_action.setChecked(self._wake_enabled)
        wake_action.triggered.connect(self.toggle_wake_word)
        menu.addAction(wake_action)
        click_action = QAction("Click-through overlay", menu)
        click_action.setCheckable(True)
        click_action.setChecked(self.settings.value("overlay/click_through", False, type=bool))
        click_action.triggered.connect(self.click_through_toggled)
        menu.addAction(click_action)
        hide_action = QAction("Hide microphone", menu)
        hide_action.triggered.connect(self.hide)
        menu.addAction(hide_action)
        menu.addSeparator()
        exit_action = QAction("Exit RADHIMAA", menu)
        exit_action.triggered.connect(self.exit_requested)
        menu.addAction(exit_action)
        self.reset_inactivity_timer()
        menu.exec_(position)

    def toggle_wake_word(self, enabled):
        self._wake_enabled = enabled
        self.settings.setValue("wake_enabled", enabled)
        self.wake_word_toggled.emit(enabled)
