import sys
import random
from PyQt5.QtWidgets import QApplication, QWidget, QLabel, QVBoxLayout
from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QPainter, QColor, QFont


class DhruvaUI(QWidget):

    def __init__(self):
        super().__init__()

        self.setFixedSize(420,180)

        self.setWindowFlags(
            Qt.FramelessWindowHint |
            Qt.WindowStaysOnTopHint |
            Qt.Tool
        )

        self.setAttribute(Qt.WA_TranslucentBackground)

        layout = QVBoxLayout()

        # -------- DHRUVA IPS NAME --------
        self.name = QLabel()
        self.name.setAlignment(Qt.AlignCenter)

        self.name.setText(
            '<span style="color:#00e5ff;font-size:30px;font-weight:bold;">RADHIMAA</span>'
            '<span style="color:silver;font-size:14px;"> IPS</span>'
        )

        # -------- STATUS --------
        self.status = QLabel("Ready")
        self.status.setAlignment(Qt.AlignCenter)
        self.status.setFont(QFont("Arial",12))
        self.status.setStyleSheet("color:white")

        layout.addWidget(self.name)
        layout.addWidget(self.status)

        self.setLayout(layout)

        # waveform bars
        self.wave = [random.randint(10,40) for _ in range(25)]

        # animation timer
        self.timer = QTimer()
        self.timer.timeout.connect(self.animate_wave)
        self.timer.start(120)

        # position bottom center of screen
        screen = QApplication.primaryScreen().geometry()
        x = (screen.width()-420)//2
        y = screen.height()-240
        self.move(x,y)

    # -------- WAVE ANIMATION --------
    def animate_wave(self):

        self.wave = [random.randint(10,40) for _ in range(25)]
        self.update()

    # -------- UPDATE STATUS --------
    def update_status(self,text):
        self.status.setText(text)

    # -------- DRAW UI --------
    def paintEvent(self,event):

        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        # background panel
        painter.setBrush(QColor(10,10,10,230))
        painter.setPen(Qt.NoPen)
        painter.drawRoundedRect(0,0,self.width(),self.height(),20,20)

        # waveform
        center = self.height()-60

        for i,value in enumerate(self.wave):

            x = 20 + i*15

            painter.setBrush(QColor(0,200,255))

            painter.drawRect(
                int(x),
                int(center - value/2),
                6,
                int(value)
            )


if __name__ == "__main__":
    import sys
    from PyQt5.QtWidgets import QApplication

    app = QApplication(sys.argv)
    window = DhruvaUI()
    window.show()
    sys.exit(app.exec_())