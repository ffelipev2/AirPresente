"""Click-through effects, annotations, and the presentation timer."""

from collections import deque
from dataclasses import dataclass, field
from math import atan2, ceil, cos, hypot, sin
from time import monotonic

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QImage, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import QWidget

from .effect_settings import LIMITS, MODES
from .win_desktop import (
    capture_pixels, cursor_pixels, exclude_overlay_from_capture, flush_desktop, key_held, monitor_rectangles,
    set_overlay_style,
)


def spotlight(painter, area, center, settings):
    diameter = settings.spot_size
    width = diameter * 1.35 if settings.spot_shape == "rectangle" else diameter
    hole = QRectF(center.x() - width / 2, center.y() - diameter / 2, width, diameter)
    softness = min(settings.spot_softness, diameter / 3)
    painter.save()
    painter.fillRect(area, QColor(4, 7, 15, round(255 * settings.spot_opacity / 100)))
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationOut)
    painter.setPen(Qt.PenStyle.NoPen)
    if settings.spot_shape == "circle":
        if softness:
            gradient = QRadialGradient(center, diameter / 2)
            gradient.setColorAt(0, QColor(0, 0, 0, 255))
            gradient.setColorAt(1 - softness / (diameter / 2), QColor(0, 0, 0, 255))
            gradient.setColorAt(1, QColor(0, 0, 0, 0))
            painter.setBrush(gradient)
        else:
            painter.setBrush(Qt.GlobalColor.black)
        painter.drawEllipse(hole)
    else:
        if softness:
            for step in range(8):
                margin = softness * step / 8
                painter.setBrush(QColor(0, 0, 0, round(255 / (9 - step))))
                painter.drawRoundedRect(hole.adjusted(margin, margin, -margin, -margin), 12, 12)
        painter.setBrush(Qt.GlobalColor.black)
        painter.drawRoundedRect(hole.adjusted(softness, softness, -softness, -softness), 8, 8)
    painter.restore()


def laser(painter, point, color, diameter, strength=1.0):
    glow = QColor(color)
    bright = glow.lighter(145)
    glow.setAlpha(round(240 * strength))
    bright.setAlpha(round(255 * strength))
    gradient = QRadialGradient(point, diameter)
    gradient.setColorAt(0, bright)
    gradient.setColorAt(0.35, glow)
    glow.setAlpha(0)
    gradient.setColorAt(1, glow)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(gradient)
    painter.drawEllipse(point, diameter, diameter)


def lens(painter, center, diameter, image, source=None):
    bounds = QRectF(center.x() - diameter / 2, center.y() - diameter / 2, diameter, diameter)
    clip = QPainterPath()
    clip.addEllipse(bounds)
    painter.save()
    painter.setClipPath(clip)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    if image.isNull():
        painter.fillRect(bounds, QColor("#20283b"))
    else:
        painter.drawImage(bounds, image, source or QRectF(image.rect()))
    painter.restore()
    painter.setPen(QPen(QColor("#b6d2ff"), 3))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawEllipse(bounds)


@dataclass
class Stroke:
    shape: str
    color: str
    width: int
    opacity: int
    points: list = field(default_factory=list)

    def paint(self, painter):
        color = QColor(self.color)
        color.setAlphaF(self.opacity / 100)
        painter.setPen(QPen(color, self.width, Qt.PenStyle.SolidLine,
                            Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        first, last = self.points[0], self.points[-1]
        if len(self.points) == 1 or first == last and self.shape != "free":
            painter.drawPoint(first)
        elif self.shape == "free":
            path = QPainterPath(first)
            for point in self.points[1:]:
                path.lineTo(point)
            painter.drawPath(path)
        elif self.shape in {"line", "arrow"}:
            painter.drawLine(first, last)
            if self.shape == "arrow":
                angle = atan2(last.y() - first.y(), last.x() - first.x())
                length = max(12, self.width * 3.5)
                for offset in (-0.55, 0.55):
                    painter.drawLine(last, QPointF(last.x() - length * cos(angle + offset),
                                                   last.y() - length * sin(angle + offset)))
        else:
            bounds = QRectF(first, last).normalized()
            if self.shape == "circle":
                radius = hypot(last.x() - first.x(), last.y() - first.y())
                painter.drawEllipse(first, radius, radius)
            else:
                painter.drawRect(bounds)


class PresentationTimer:
    def __init__(self):
        self.seconds = 0
        self.started = None
        self.visible = False

    def remaining(self, now):
        if self.started is None:
            return self.seconds
        return max(0, self.seconds - (now - self.started))

    def toggle(self, duration, now):
        self.visible = True
        if self.started is not None:
            self.seconds = self.remaining(now)
            self.started = None
        else:
            self.seconds = self.seconds or duration
            self.started = now

    def reset(self, duration):
        self.seconds = duration
        self.started = None
        self.visible = True

    def update(self, now):
        if self.started is not None and self.remaining(now) <= 0:
            self.seconds = 0
            self.started = None


class ScreenOverlay(QWidget):
    def __init__(self, screen, controller):
        flags = (Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool |
                 Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowTransparentForInput |
                 Qt.WindowType.WindowDoesNotAcceptFocus)
        super().__init__(None, flags)
        self.controller = controller
        self.screen_ref = screen
        self.capture_excluded = False
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        # Bind the native window to its output before assigning logical geometry.
        self.winId()
        self.windowHandle().setScreen(screen)
        self.setGeometry(screen.geometry())
        set_overlay_style(int(self.winId()))

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.controller.paint(self, painter)
        painter.end()


class Effects(QObject):
    changed = Signal()
    escape_pressed = Signal()
    error = Signal(str)

    def __init__(self, app, settings, parent=None):
        super().__init__(parent)
        self.app, self.settings = app, settings
        self.base_mode = "normal"
        self.mode = "normal"
        self.momentary_mode = None
        self.motion_laser = False
        self.surfaces = {}
        self.physical = {}
        self.frozen = {}
        self.strokes = []
        self.redo_strokes = []
        self.active_stroke = None
        self.show_ink = False
        self.trail = deque(maxlen=84)
        self.pointer = QPointF(QCursor.pos())
        self.lens_image = QImage()
        self.lens_snapshot = {}
        self.clock = PresentationTimer()
        self.clock_second = None
        self.escape_was_held = False
        self.frame = QTimer(self, interval=32, timerType=Qt.TimerType.PreciseTimer)
        self.frame.timeout.connect(self.tick)
        self.app.screenAdded.connect(self.add_screen)
        self.app.screenRemoved.connect(self.remove_screen)
        for screen in self.app.screens():
            self.add_screen(screen)

    def add_screen(self, screen):
        screen.geometryChanged.connect(self.refresh_geometry)
        self.physical = monitor_rectangles()
        self.refresh_visibility()

    def remove_screen(self, screen):
        surface = self.surfaces.pop(screen, None)
        if surface:
            surface.close()
            surface.deleteLater()
        self.frozen.pop(screen, None)
        self.lens_snapshot.pop(screen, None)
        self.physical = monitor_rectangles()
        self.refresh_visibility()

    def refresh_geometry(self, _rect):
        self.physical = monitor_rectangles()
        for screen, surface in self.surfaces.items():
            surface.setGeometry(screen.geometry())

    def set_mode(self, mode):
        if mode not in MODES:
            return
        self.motion_laser = False
        self.base_mode = mode
        self.update_mode()

    def set_momentary_mode(self, mode):
        if mode == self.momentary_mode:
            return
        if self.momentary_mode is None and mode == self.base_mode:
            self.base_mode = "normal"
        if mode is not None:
            self.motion_laser = False
        self.momentary_mode = mode
        self.update_mode()

    def set_motion_laser(self, visible):
        if visible != self.motion_laser:
            self.motion_laser = visible
            self.update_mode()

    def update_mode(self):
        mode = self.momentary_mode or ("laser" if self.motion_laser else self.base_mode)
        if self.mode == "drawing" and mode != "drawing":
            self.end_stroke()
        if mode == "drawing":
            self.show_ink = True
        elif mode == "normal" and not self.frozen:
            self.show_ink = False
        if mode != self.mode:
            self.trail.clear()
            self.lens_image = QImage()
            self.lens_snapshot.clear()
        self.mode = mode
        self.refresh_visibility()

    def cycle(self):
        choices = tuple(MODES)
        self.set_mode(choices[(choices.index(self.base_mode) + 1) % len(choices)])

    def resize_effect(self, direction):
        fields = {"spotlight": ("spot_size", 24), "magnifier": ("lens_size", 24),
                  "laser": ("laser_size", 2), "drawing": ("ink_width", 1)}
        if self.mode in fields:
            field, increment = fields[self.mode]
            low, high = LIMITS[field]
            value = getattr(self.settings, field) + direction * increment
            setattr(self.settings, field, max(low, min(high, value)))
            self.refresh_visibility()

    def toggle_stroke(self):
        if self.active_stroke is not None:
            self.end_stroke()
        else:
            self.set_mode("drawing")
            settings = self.settings
            self.active_stroke = Stroke(settings.ink_shape, settings.ink_color, settings.ink_width,
                                        settings.ink_opacity, [QPointF(QCursor.pos())])
        self.refresh_visibility()

    def end_stroke(self):
        if self.active_stroke is not None:
            self.strokes.append(self.active_stroke)
            self.active_stroke = None
            self.redo_strokes.clear()

    def undo(self):
        self.end_stroke()
        if self.strokes:
            self.redo_strokes.append(self.strokes.pop())
        self.refresh_visibility()

    def redo(self):
        if self.active_stroke is None and self.redo_strokes:
            self.strokes.append(self.redo_strokes.pop())
            self.show_ink = True
        self.refresh_visibility()

    def clear(self):
        self.active_stroke = None
        self.strokes.clear()
        self.redo_strokes.clear()
        self.refresh_visibility()

    def screen_bounds(self, screen):
        native = self.physical.get(screen.name().casefold())
        if native is not None:
            return native
        geometry = screen.geometry()
        scale = screen.devicePixelRatio()
        for candidate in self.physical.values():
            if candidate[:2] == (geometry.x(), geometry.y()):
                return candidate
        return geometry.x(), geometry.y(), round(geometry.width() * scale), round(geometry.height() * scale)

    def toggle_freeze(self):
        if self.frozen:
            self.frozen.clear()
        else:
            snapshot = self.snapshot_desktop()
            if not snapshot or any(image.isNull() for image in snapshot.values()):
                self.error.emit("Windows no pudo capturar todas las pantallas.")
                return
            self.frozen = snapshot
        self.refresh_visibility()

    def snapshot_desktop(self):
        self.physical = monitor_rectangles()
        hide = [surface for surface in self.surfaces.values()
                if surface.isVisible() and not surface.capture_excluded]
        for surface in hide:
            surface.hide()
        if hide:
            flush_desktop()
        try:
            return {screen: capture_pixels(*self.screen_bounds(screen)) for screen in self.app.screens()}
        finally:
            for surface in hide:
                surface.show()

    def toggle_timer(self):
        self.clock.toggle(self.settings.minutes * 60, monotonic())
        self.refresh_visibility()

    def reset_timer(self):
        self.clock.reset(self.settings.minutes * 60)
        self.refresh_visibility()

    def hide_timer(self):
        self.clock.visible = False
        self.refresh_visibility()

    def stop(self):
        self.end_stroke()
        self.base_mode = "normal"
        self.mode = "normal"
        self.momentary_mode = None
        self.motion_laser = False
        self.show_ink = False
        self.trail.clear()
        self.lens_snapshot.clear()
        self.frozen.clear()
        self.clock.visible = False
        self.refresh_visibility()

    def refresh_visibility(self):
        visible = (self.mode != "normal" or self.frozen or self.clock.visible
                   or self.show_ink and self.strokes)
        if visible:
            for screen in self.app.screens():
                if screen not in self.surfaces:
                    self.surfaces[screen] = ScreenOverlay(screen, self)
                surface = self.surfaces[screen]
                if not surface.isVisible():
                    surface.show()
                    surface.capture_excluded = exclude_overlay_from_capture(int(surface.winId()))
                surface.update()
            if (self.mode == "magnifier" and not self.frozen
                    and any(not surface.capture_excluded for surface in self.surfaces.values())
                    and not self.lens_snapshot):
                self.lens_snapshot = self.snapshot_desktop()
                self.error.emit("La lupa amplía una instantánea porque Windows no puede excluir la superposición.")
            if not self.frame.isActive():
                self.escape_was_held = key_held(0x1B)
                self.frame.start()
        else:
            self.frame.stop()
            for surface in self.surfaces.values():
                surface.hide()
        self.changed.emit()

    def tick(self):
        escape = key_held(0x1B)
        if escape and not self.escape_was_held:
            self.escape_pressed.emit()
            return
        self.escape_was_held = escape
        now = monotonic()
        running = self.clock.started is not None
        self.clock.update(now)
        if running and self.clock.started is None:
            self.changed.emit()
        point = QPointF(QCursor.pos())
        moved = point != self.pointer
        drawing = self.active_stroke is not None and point != self.active_stroke.points[-1]
        if drawing:
            points = self.active_stroke.points
            if self.active_stroke.shape == "free" or len(points) == 1:
                points.append(point)
            else:
                points[-1] = point
        if self.mode == "laser" and moved:
            self.trail.append((self.pointer, now))
        trail_changed = bool(self.trail)
        while self.trail and now - self.trail[0][1] >= self.settings.laser_trail / 1000:
            self.trail.popleft()
        self.pointer = point
        if self.mode == "magnifier":
            self.sample_lens()
        second = ceil(self.clock.remaining(now)) if self.clock.visible else None
        timer_changed = second != self.clock_second or self.clock.visible and moved
        self.clock_second = second
        if (drawing or timer_changed or self.mode == "magnifier"
                or moved and self.mode == "spotlight" or self.mode == "laser" and (moved or trail_changed)):
            for surface in self.surfaces.values():
                surface.update()

    def sample_lens(self):
        screen = self.app.screenAt(self.pointer.toPoint())
        position = cursor_pixels()
        if screen is None or position is None:
            self.lens_image = QImage()
            return
        x, y, width, height = self.screen_bounds(screen)
        pixels = max(2, round(self.settings.lens_size * screen.devicePixelRatio() * 100 / self.settings.lens_zoom))
        edge = min(pixels, width, height)
        left = max(x, min(x + width - edge, position[0] - edge // 2))
        top = max(y, min(y + height - edge, position[1] - edge // 2))
        frozen = self.frozen.get(screen) or self.lens_snapshot.get(screen)
        self.lens_image = (frozen.copy(left - x, top - y, edge, edge) if frozen is not None
                           else capture_pixels(left, top, edge, edge))

    def paint(self, surface, painter):
        screen = surface.screen_ref
        local = self.pointer - QPointF(screen.geometry().topLeft())
        image = self.frozen.get(screen)
        bounds = QRectF(surface.rect())
        if self.mode == "spotlight":
            spotlight(painter, bounds, local, self.settings)
        if image is not None:
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationOver)
            painter.drawImage(bounds, image)
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        if self.mode == "magnifier" and screen == self.app.screenAt(self.pointer.toPoint()):
            lens(painter, local, self.settings.lens_size, self.lens_image)
        origin = QPointF(screen.geometry().topLeft())
        if self.show_ink:
            painter.save()
            painter.translate(-origin)
            for stroke in self.strokes:
                stroke.paint(painter)
            if self.active_stroke is not None:
                self.active_stroke.paint(painter)
            painter.restore()
        if self.mode == "laser":
            duration = self.settings.laser_trail / 1000
            now = monotonic()
            if duration:
                for point, stamp in self.trail:
                    strength = max(0.0, 1 - (now - stamp) / duration)
                    laser(painter, point - origin, self.settings.laser_color,
                          self.settings.laser_size * 0.7, strength * 0.7)
            laser(painter, local, self.settings.laser_color, self.settings.laser_size)
        if self.clock.visible and screen == (self.app.screenAt(self.pointer.toPoint()) or self.app.primaryScreen()):
            self.paint_clock(painter, surface.width())

    def paint_clock(self, painter, width):
        seconds = ceil(self.clock.remaining(monotonic()))
        minutes, seconds_part = divmod(seconds, 60)
        urgent = seconds <= self.settings.alert_seconds
        color = QColor("#ff6778" if seconds == 0 else "#ffd08a" if urgent else "#cbdcff")
        rect = QRectF(width - 122, 18, 102, 42)
        painter.setPen(QPen(color, 1))
        painter.setBrush(QColor(14, 19, 33, 231))
        painter.drawRoundedRect(rect, 9, 9)
        font = painter.font()
        font.setPointSize(15)
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, f"{minutes:02}:{seconds_part:02}")
