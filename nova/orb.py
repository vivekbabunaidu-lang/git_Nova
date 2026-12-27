import math
import random
import sys

from PySide6.QtCore import Qt, QTimer, Signal, QPointF, QRectF
from PySide6.QtGui import (
    QPainter, QColor, QRadialGradient, QLinearGradient, QBrush, QPen,
    QAction, QPainterPath, QImage, QPolygonF,
)
from PySide6.QtWidgets import QWidget, QMenu, QApplication, QGridLayout

TAU = math.tau

# (rim / line colour, deep colour, highlight colour)
CYAN = ((40, 225, 245), (0, 95, 125), (200, 255, 255))
RED = ((255, 80, 95), (130, 20, 40), (255, 215, 215))

CAPTIONS = {
    "idle": ("Idle", "Always here..."),
    "listening": ("Listening", "I'm listening..."),
    "thinking": ("Thinking", "Let me think..."),
    "speaking": ("Speaking", "Here you go..."),
    "activated": ("Activated", "Let's do this..."),
    "alert": ("Alert", "Attention needed!"),
}


def rgba(c, a):
    return QColor(c[0], c[1], c[2], max(0, min(255, int(a))))


def rotate(x, y, z, ax, ay, az):
    y, z = y * math.cos(ax) - z * math.sin(ax), y * math.sin(ax) + z * math.cos(ax)
    x, z = x * math.cos(ay) + z * math.sin(ay), -x * math.sin(ay) + z * math.cos(ay)
    x, y = x * math.cos(az) - y * math.sin(az), x * math.sin(az) + y * math.cos(az)
    return x, y, z


class NovaOrb(QWidget):
    status_changed = Signal(str)
    quit_requested = Signal()

    W, H = 270, 290
    CX, CY = 135, 120
    R = 66

    def __init__(self):
        super().__init__()

        self.listener = None
        self.status = "Idle"
        self.phase = 0.0
        self.drag_pos = None

        rng = random.Random(7)
        self.dust = [
            (rng.random() * TAU, 0.95 + rng.random() * 0.85,
             rng.random() * TAU, 0.5 + rng.random() * 1.1)
            for _ in range(70)
        ]

        self.status_changed.connect(self._show_status)
        self.quit_requested.connect(QApplication.quit)

        self.setWindowTitle("NOVA")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.resize(self.W, self.H)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._animate)
        self.timer.start(30)

        self.setToolTip("NOVA — right-click for options")

    # ---------------- state ----------------
    def _animate(self):
        self.phase += 0.045
        self.update()

    def set_status(self, status):
        self.status_changed.emit(str(status))

    def _show_status(self, status):
        self.status = status
        self.update()

    def _state(self):
        value = self.status.lower()
        rules = (
            ("alert", ("alert", "error", "fail", "warn")),
            ("activated", ("activat", "wake", "awake")),
            ("listening", ("listen", "record", "hearing")),
            ("thinking", ("think", "process", "working")),
            ("speaking", ("speak", "talking", "respond")),
        )
        for state, words in rules:
            if any(word in value for word in words):
                return state
        return "idle"

    # ---------------- painting ----------------
    def paintEvent(self, event):
        state = self._state()
        pal = RED if state == "alert" else CYAN
        ratio = self.devicePixelRatioF()

        # Draw the light on an off-screen layer so it can be blended additively
        layer = QImage(int(self.W * ratio), int(self.H * ratio),
                       QImage.Format.Format_ARGB32_Premultiplied)
        layer.setDevicePixelRatio(ratio)
        layer.fill(Qt.GlobalColor.transparent)

        g = QPainter(layer)
        g.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._backdrop(g, pal)
        g.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        getattr(self, "_draw_" + state)(g, pal)
        g.end()

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.drawImage(0, 0, layer)
        self._caption(p, state, pal)
        p.end()

    def _backdrop(self, g, pal):
        cx, cy = self.CX, self.CY
        grad = QRadialGradient(cx, cy, 130)
        grad.setColorAt(0.0, QColor(2, 14, 20, 225))
        grad.setColorAt(0.6, QColor(2, 14, 20, 170))
        grad.setColorAt(1.0, QColor(2, 14, 20, 0))
        g.setPen(Qt.PenStyle.NoPen)
        g.setBrush(QBrush(grad))
        g.drawEllipse(QPointF(cx, cy), 130, 120)

    def _glow_path(self, g, path, color, alpha, width=1.0):
        g.setBrush(Qt.BrushStyle.NoBrush)
        for extra, factor in ((7.0, 0.07), (3.0, 0.18), (0.0, 1.0)):
            g.setPen(QPen(rgba(color, alpha * factor), width + extra))
            g.drawPath(path)

    def _sphere(self, g, pal, r, strength=1.0):
        main, deep, hi = pal
        cx, cy = self.CX, self.CY
        center = QPointF(cx, cy)

        halo = QRadialGradient(cx, cy, r * 1.55)
        halo.setColorAt(0.0, rgba(main, 0))
        halo.setColorAt(0.58, rgba(main, 10))
        halo.setColorAt(0.66, rgba(main, 55 * strength))
        halo.setColorAt(1.0, rgba(main, 0))
        g.setPen(Qt.PenStyle.NoPen)
        g.setBrush(QBrush(halo))
        g.drawEllipse(center, r * 1.55, r * 1.55)

        body = QRadialGradient(cx, cy, r)
        body.setColorAt(0.0, rgba(deep, 15))
        body.setColorAt(0.65, rgba(deep, 50))
        body.setColorAt(0.92, rgba(main, 95 * strength))
        body.setColorAt(1.0, rgba(hi, 120 * strength))
        g.setBrush(QBrush(body))
        g.drawEllipse(center, r, r)

        # bright crescent along the lower-left and upper-right edges
        for start, span, a in ((195, 100, 170), (25, 80, 120)):
            for width, factor in ((8, 0.12), (4, 0.3), (1.6, 1.0)):
                g.setPen(QPen(rgba(hi, a * factor * strength), width,
                              Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                g.drawArc(QRectF(cx - r + 1, cy - r + 1, 2 * r - 2, 2 * r - 2),
                          start * 16, span * 16)

    def _veils(self, g, pal, r, speed=1.0, count=3, wave=0.55, strength=1.0):
        """Silky ribbons: bundles of thin curves wrapped on a rotating sphere."""
        main, _, hi = pal
        t = self.phase * speed
        strands = 14
        for v in range(count):
            ax = 0.9 + v * 1.25 + math.sin(t * 0.31 + v) * 0.35
            ay = t * (0.22 + 0.07 * v) + v * 2.1
            az = v * 1.05 + math.sin(t * 0.23 + v * 2) * 0.45
            edges = []
            for s in range(strands):
                f = s / (strands - 1)
                pts = []
                for i in range(73):
                    lon = i / 72 * TAU
                    lat = (wave * math.sin(2 * lon + t * 0.9 + v + f * 1.1)
                           + (f - 0.5) * 0.55 * (0.35 + abs(math.sin(lon + v + t * 0.4))))
                    x, y, _z = rotate(math.cos(lat) * math.cos(lon),
                                      math.sin(lat),
                                      math.cos(lat) * math.sin(lon), ax, ay, az)
                    pts.append(QPointF(self.CX + x * r * 0.98, self.CY + y * r * 0.98))
                path = QPainterPath()
                path.addPolygon(QPolygonF(pts))
                edge = s in (0, strands - 1)
                if edge:
                    edges.append(pts)
                    self._glow_path(g, path, hi if s == 0 else main,
                                    (100 if s == 0 else 70) * strength, 0.9)
                else:
                    g.setBrush(Qt.BrushStyle.NoBrush)
                    g.setPen(QPen(rgba(main, 30 * strength), 0.7))
                    g.drawPath(path)
            sheet = QPainterPath()
            sheet.addPolygon(QPolygonF(edges[0] + edges[1][::-1]))
            g.setPen(Qt.PenStyle.NoPen)
            g.setBrush(rgba(main, 24 * strength))
            g.drawPath(sheet)

    def _ellipse_path(self, rx, ry, tilt, start=0.0, span=1.0):
        c, s = math.cos(tilt), math.sin(tilt)
        path = QPainterPath()
        for i in range(97):
            a = start + i / 96 * TAU * span
            x, y = math.cos(a) * rx, math.sin(a) * ry
            point = QPointF(self.CX + x * c - y * s, self.CY + x * s + y * c)
            path.moveTo(point) if i == 0 else path.lineTo(point)
        return path

    def _spark(self, g, color, x, y, size, alpha):
        grad = QRadialGradient(x, y, size * 3)
        grad.setColorAt(0.0, rgba(color, alpha))
        grad.setColorAt(0.35, rgba(color, alpha * 0.45))
        grad.setColorAt(1.0, rgba(color, 0))
        g.setPen(Qt.PenStyle.NoPen)
        g.setBrush(QBrush(grad))
        g.drawEllipse(QPointF(x, y), size * 3, size * 3)

    def _dust_cloud(self, g, pal, amount, speed=0.2):
        for angle, dist, seed, size in self.dust[:amount]:
            a = angle + self.phase * speed / dist
            alpha = 60 + 150 * abs(math.sin(self.phase * 1.4 + seed))
            self._spark(g, pal[2],
                        self.CX + math.cos(a) * dist * self.R,
                        self.CY + math.sin(a) * dist * self.R * 0.9,
                        size * 0.8, alpha)

    # ---------------- the six designs ----------------
    def _draw_idle(self, g, pal):
        r = self.R + math.sin(self.phase * 1.2) * 1.5
        self._sphere(g, pal, r)
        self._veils(g, pal, r, speed=0.6, count=2)
        self._glow_path(g, self._ellipse_path(r * 1.28, r * 1.25, 0), pal[0], 40, 0.8)
        self._glow_path(g, self._ellipse_path(r * 1.36, r * 0.36, -0.22, -0.3, 0.62),
                        pal[0], 110, 0.9)
        self._dust_cloud(g, pal, 14, 0.1)

    def _draw_listening(self, g, pal):
        r = self.R + math.sin(self.phase * 4) * 2
        self._sphere(g, pal, r)
        self._veils(g, pal, r, speed=1.1, count=2)
        g.setBrush(Qt.BrushStyle.NoBrush)
        for i in range(4):
            rad = r + 14 + i * 12
            beat = 0.55 + 0.45 * math.sin(self.phase * 5 - i * 1.1)
            span = 34 - i * 2
            rect = QRectF(self.CX - rad, self.CY - rad, rad * 2, rad * 2)
            for start in (-span, 180 - span):
                for width, factor in ((6, 0.15), (1.8, 1.0)):
                    g.setPen(QPen(rgba(pal[0], (230 - i * 45) * beat * factor), width,
                                  Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                    g.drawArc(rect, start * 16, span * 2 * 16)
        self._dust_cloud(g, pal, 20)

    def _draw_thinking(self, g, pal):
        r = self.R - 4
        self._sphere(g, pal, r, 0.75)
        self._veils(g, pal, r, speed=1.9, count=3, wave=0.75, strength=0.7)
        for i in range(6):
            tilt = i * 0.55 + self.phase * (0.18 if i % 2 else -0.13)
            rx, ry = r * (1.38 + 0.07 * (i % 3)), r * (0.38 + 0.11 * i)
            self._glow_path(g, self._ellipse_path(rx, ry, tilt), pal[0], 75, 0.7)
            a = self.phase * (1.1 + i * 0.17) + i * 2
            x, y = math.cos(a) * rx, math.sin(a) * ry
            self._spark(g, pal[2],
                        self.CX + x * math.cos(tilt) - y * math.sin(tilt),
                        self.CY + x * math.sin(tilt) + y * math.cos(tilt), 2.2, 255)
        self._dust_cloud(g, pal, 45, 0.5)

    def _draw_speaking(self, g, pal):
        voice = abs(math.sin(self.phase * 6) * math.sin(self.phase * 2.3))
        r = self.R - 6 + voice * 4
        self._sphere(g, pal, r)
        self._veils(g, pal, r, speed=1.3, count=2)
        tilt = -0.36 + math.sin(self.phase * 0.8) * 0.05
        for i in range(9):
            self._glow_path(g, self._ellipse_path(r * (1.42 + i * 0.022),
                                                  r * (0.34 + i * 0.013), tilt),
                            pal[2] if i == 4 else pal[0], 190 if i == 4 else 55, 0.9)
        # waveform on both sides
        for side in (-1, 1):
            for i in range(11):
                x = self.CX + side * (r + 30 + i * 3.8)
                envelope = math.sin((i + 0.5) / 11 * math.pi)
                h = 2 + envelope * 17 * abs(math.sin(self.phase * 7 + i * 1.7))
                g.setPen(QPen(rgba(pal[2], 200), 1.6,
                              Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                g.drawLine(QPointF(x, self.CY - h), QPointF(x, self.CY + h))
        self._dust_cloud(g, pal, 30, 0.4)

    def _draw_activated(self, g, pal):
        r = self.R - 2
        self._sphere(g, pal, r * 0.85, 0.45)
        self._veils(g, pal, r * 0.95, speed=2.4, count=2, wave=0.8, strength=0.7)
        for i in range(10):
            tilt = -0.25 + math.sin(self.phase * 0.7 + i) * 0.4 + (i % 2) * 0.55
            start = self.phase * (1.5 if i % 2 else -1.2) + i
            self._glow_path(g, self._ellipse_path(r * (1.0 + i * 0.09),
                                                  r * (0.26 + i * 0.05),
                                                  tilt, start, 0.7),
                            pal[0], 135, 1.0)
        # vertical beam
        beam = QLinearGradient(0, self.CY - 112, 0, self.CY + 112)
        beam.setColorAt(0.0, rgba(pal[2], 0))
        beam.setColorAt(0.5, rgba(pal[2], 230))
        beam.setColorAt(1.0, rgba(pal[2], 0))
        g.setPen(Qt.PenStyle.NoPen)
        g.setBrush(QBrush(beam))
        g.drawRect(QRectF(self.CX - 0.9, self.CY - 112, 1.8, 224))
        # core flare
        pulse = 1 + 0.18 * math.sin(self.phase * 5)
        self._spark(g, pal[0], self.CX, self.CY, 17 * pulse, 220)
        self._spark(g, (255, 255, 255), self.CX, self.CY, 6 * pulse, 255)
        self._dust_cloud(g, pal, 70, 0.9)

    def _draw_alert(self, g, pal):
        beat = 0.5 + 0.5 * math.sin(self.phase * 5)
        r = self.R - 2 + beat * 2
        self._sphere(g, pal, r, 0.65 + 0.35 * beat)
        self._veils(g, pal, r, speed=0.9, count=2, strength=0.8)
        self._glow_path(g, self._ellipse_path(r * 1.38, r * 1.38, 0),
                        pal[0], 60 + 90 * beat, 0.9)
        bx, by = self.CX + r * 0.35, self.CY + r * 0.45
        g.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        g.setPen(QPen(rgba(pal[2], 240), 1.8))
        g.setBrush(rgba((200, 30, 55), 245))
        g.drawEllipse(QPointF(bx, by), 13, 13)
        g.setPen(QPen(rgba(pal[2], 255), 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        g.drawLine(QPointF(bx, by - 7), QPointF(bx, by + 1))
        g.drawPoint(QPointF(bx, by + 6.5))

    # ---------------- icon and caption ----------------
    def _caption(self, p, state, pal):
        x, y = self.CX, 236
        color = rgba(pal[0], 255)
        p.setPen(Qt.PenStyle.NoPen)
        fade = QRadialGradient(x, 258, 75)
        fade.setColorAt(0.0, QColor(2, 14, 20, 225))
        fade.setColorAt(0.65, QColor(2, 14, 20, 160))
        fade.setColorAt(1.0, QColor(2, 14, 20, 0))
        p.setBrush(QBrush(fade))
        p.drawEllipse(QPointF(x, 258), 75, 38)

        p.setPen(QPen(color, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                      Qt.PenJoinStyle.RoundJoin))
        p.setBrush(Qt.BrushStyle.NoBrush)

        if state == "idle":
            p.setBrush(color)
            p.drawEllipse(QPointF(x, y), 4, 4)
        elif state == "listening":
            p.drawRoundedRect(QRectF(x - 3, y - 8, 6, 11), 3, 3)
            p.drawArc(QRectF(x - 6, y - 6, 12, 12), 180 * 16, 180 * 16)
            p.drawLine(QPointF(x, y + 6), QPointF(x, y + 9))
        elif state == "thinking":
            p.drawEllipse(QRectF(x - 8, y - 6, 9, 13))
            p.drawEllipse(QRectF(x - 1, y - 6, 9, 13))
            p.drawLine(QPointF(x - 5, y), QPointF(x - 2, y))
            p.drawLine(QPointF(x + 2, y + 1), QPointF(x + 5, y + 1))
        elif state == "speaking":
            for i, h in enumerate((3, 7, 9, 5, 2)):
                p.drawLine(QPointF(x - 8 + i * 4, y - h), QPointF(x - 8 + i * 4, y + h))
        elif state == "activated":
            star = QPainterPath(QPointF(x, y - 9))
            for px, py in ((x + 9, y), (x, y + 9), (x - 9, y), (x, y - 9)):
                star.quadTo(QPointF(x, y), QPointF(px, py))
            p.setBrush(color)
            p.drawPath(star)
        else:
            p.drawPolygon(QPolygonF([QPointF(x, y - 8), QPointF(x + 9, y + 7),
                                     QPointF(x - 9, y + 7)]))
            p.drawLine(QPointF(x, y - 3), QPointF(x, y + 2))
            p.drawPoint(QPointF(x, y + 5))

        title, sub = CAPTIONS[state]
        font = p.font()
        font.setPointSize(10)
        p.setFont(font)
        p.setPen(QColor(225, 245, 250, 240))
        p.drawText(QRectF(0, 248, self.W, 18), Qt.AlignmentFlag.AlignHCenter, title)
        font.setPointSize(8)
        p.setFont(font)
        p.setPen(QColor(160, 195, 205, 220))
        p.drawText(QRectF(0, 267, self.W, 16), Qt.AlignmentFlag.AlignHCenter, sub)

    # ---------------- mouse and menu ----------------
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.drag_pos = (
                event.globalPosition().toPoint()
                - self.frameGeometry().topLeft()
            )

        elif event.button() == Qt.MouseButton.RightButton:
            menu = QMenu(self)

            talk = QAction("Talk now", self)
            paused = (
                self.listener is not None
                and self.listener.paused.is_set()
            )
            pause = QAction(
                "Resume listening" if paused else "Pause listening", self
            )
            hush = QAction("Stop talking", self)
            exit_action = QAction("Exit NOVA", self)

            talk.triggered.connect(self._talk)
            hush.triggered.connect(self._hush)
            pause.triggered.connect(self._toggle_pause)
            exit_action.triggered.connect(QApplication.quit)

            menu.addActions([talk, hush, pause])
            menu.addSeparator()
            menu.addAction(exit_action)
            menu.exec(event.globalPosition().toPoint())

    def mouseMoveEvent(self, event):
        if (
            self.drag_pos is not None
            and event.buttons() & Qt.MouseButton.LeftButton
        ):
            self.move(event.globalPosition().toPoint() - self.drag_pos)

    def mouseReleaseEvent(self, event):
        self.drag_pos = None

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
        self.set_status("Paused" if paused.is_set() else "Listening")


if __name__ == "__main__":
    # Preview: all six states side by side. Press Esc or close to quit.
    class Gallery(QWidget):
        def __init__(self):
            super().__init__()
            self.setWindowTitle("NOVA states")
            self.setStyleSheet("background:#041015;")
            grid = QGridLayout(self)
            for i, state in enumerate(CAPTIONS):
                orb = NovaOrb()
                orb.setWindowFlags(Qt.WindowType.Widget)
                orb.setFixedSize(NovaOrb.W, NovaOrb.H)
                orb.set_status(state)
                grid.addWidget(orb, i // 3, i % 3)

        def keyPressEvent(self, event):
            if event.key() == Qt.Key.Key_Escape:
                self.close()

    app = QApplication(sys.argv)
    window = Gallery()
    window.show()
    sys.exit(app.exec())
