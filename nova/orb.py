import math

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QPainter, QColor, QRadialGradient, QBrush, QAction
from PySide6.QtWidgets import QWidget, QMenu, QVBoxLayout, QLabel, QApplication

class NovaOrb(QWidget):
    status_changed = Signal(str)  # lets background threads update the orb safely
    quit_requested = Signal()

    def __init__(self):
        super().__init__()
        self.listener = None
        self.status_changed.connect(self._show_status)
        self.quit_requested.connect(QApplication.quit)
        self.status = "Idle"
        self.phase = 0
        self.drag_pos = None
        self.setWindowTitle("NOVA")
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint |
                            Qt.WindowType.WindowStaysOnTopHint |
                            Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.resize(180, 180)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._animate)
        self.timer.start(40)
        self.setToolTip("NOVA — right-click for options")

    def _animate(self):
        self.phase = (self.phase + 1) % 100
        self.update()

    def set_status(self, status):
        self.status_changed.emit(status)

    def _show_status(self, status):
        self.status = status
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pulse = 5 * (1 + math.sin(self.phase / 8))
        grad = QRadialGradient(90, 82, 70 + pulse)
        grad.setColorAt(0.0, QColor(180, 250, 255, 230))
        grad.setColorAt(0.28, QColor(30, 190, 255, 190))
        grad.setColorAt(0.65, QColor(0, 90, 210, 100))
        grad.setColorAt(1.0, QColor(0, 30, 100, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(grad))
        p.drawEllipse(12, 5, 156, 156)
        p.setPen(QColor(220, 250, 255))
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignHCenter,
                   f"NOVA  •  {self.status}")
        p.end()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        elif event.button() == Qt.MouseButton.RightButton:
            menu = QMenu(self)
            talk = QAction("Talk now", self)
            paused = self.listener is not None and self.listener.paused.is_set()
            pause = QAction("Resume listening" if paused else "Pause listening", self)
            exit_action = QAction("Exit NOVA", self)
            hush = QAction("Stop talking", self)
            hush.triggered.connect(self._hush)
            menu.addActions([talk, hush, pause])
            menu.addSeparator()
            menu.addAction(exit_action)
            talk.triggered.connect(self._talk)
            pause.triggered.connect(self._toggle_pause)
            exit_action.triggered.connect(QApplication.quit)
            menu.exec(event.globalPosition().toPoint())

    def _talk(self):
        if self.listener:
            self.listener.talk_now.set()

    def _hush(self):
        if self.listener:
            self.listener.stop_talking.set()
            import sounddevice as sd
            sd.stop()

    def _toggle_pause(self):
        if not self.listener:
            return
        paused = self.listener.paused
        paused.clear() if paused.is_set() else paused.set()
        self.set_status("Paused" if paused.is_set() else "Say Hey Nova")

    def mouseMoveEvent(self, event):
        if self.drag_pos is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self.drag_pos)

    def mouseReleaseEvent(self, event):
        self.drag_pos = None
