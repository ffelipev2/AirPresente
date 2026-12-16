"""Presentation controls and a local preview of the desktop effects."""

from dataclasses import replace

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import (
    QCheckBox, QColorDialog, QComboBox, QFormLayout, QGridLayout, QHBoxLayout, QSpinBox,
    QStackedWidget, QWidget,
)

from .effect_settings import LIMITS, MODES, SHAPES
from .overlay import laser, lens, spotlight
from .views import Page, button, label, panel


class EffectPreview(QWidget):
    def __init__(self, settings):
        super().__init__()
        self.settings = settings
        self.mode = "spotlight"
        self.position = QPointF()
        self.setMouseTracking(True)
        self.setMinimumHeight(226)
        self.setAccessibleName("Vista previa interactiva")

    def mouseMoveEvent(self, event):
        self.position = event.position()
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        area = QRectF(self.rect())
        source = QImage(self.size(), QImage.Format.Format_RGB32)
        scene = QPainter(source)
        scene.fillRect(area, QColor("#202b45"))
        scene.fillRect(QRectF(20, 18, area.width() - 40, 30), QColor("#314166"))
        scene.setPen(QColor("#edf3ff"))
        scene.drawText(QRectF(28, 18, area.width() - 56, 30),
                       Qt.AlignmentFlag.AlignVCenter, "Vista previa")
        for index, height in enumerate((42, 76, 55, 110, 91, 126)):
            x = area.width() * (0.14 + index * 0.126)
            scene.fillRect(QRectF(x, area.height() - 24 - height, area.width() * 0.07, height),
                           QColor("#85aaff" if index % 2 else "#635bd1"))
        scene.end()
        center = self.position if not self.position.isNull() else area.center()
        sample = replace(self.settings,
                         spot_size=max(54, min(round(self.settings.spot_size * 0.43), round(area.height() * 0.78))),
                         spot_softness=round(self.settings.spot_softness * 0.45))
        painter.drawImage(0, 0, source)
        if self.mode == "spotlight":
            mask = QImage(self.size(), QImage.Format.Format_ARGB32_Premultiplied)
            mask.fill(Qt.GlobalColor.transparent)
            layer = QPainter(mask)
            layer.setRenderHint(QPainter.RenderHint.Antialiasing)
            spotlight(layer, area, center, sample)
            layer.end()
            painter.drawImage(0, 0, mask)
        elif self.mode == "magnifier":
            diameter = max(64, min(155, self.settings.lens_size * 0.46))
            edge = diameter * 100 / self.settings.lens_zoom
            x = max(0.0, min(area.width() - edge, center.x() - edge / 2))
            y = max(0.0, min(area.height() - edge, center.y() - edge / 2))
            lens(painter, center, diameter, source, QRectF(x, y, edge, edge))
        elif self.mode == "laser":
            laser(painter, center, self.settings.laser_color, self.settings.laser_size * 0.8)
        painter.end()


class PresentationView(Page):
    def __init__(self, effects, change_setting):
        super().__init__("Modos interactivos", "Mueve el puntero sobre la vista previa o muestra el efecto sobre el escritorio.")
        self.effects = effects
        self.settings = effects.settings
        self.change_setting = change_setting
        self.controls = {}
        self.preview = EffectPreview(self.settings)
        self.mode = QComboBox()
        self.mode.setAccessibleName("Modo interactivo")
        for name, title in MODES.items():
            self.mode.addItem(title, name)
        self.mode.setCurrentIndex(self.mode.findData("spotlight"))
        self.live = button("Mostrar en pantalla", "primary")
        self.live.clicked.connect(lambda: self.effects.set_mode(self.mode.currentData()))
        self.stop = button("Ocultar efectos")
        self.stop.clicked.connect(effects.stop)
        self.enable_actions = QCheckBox("Activar acciones del mando")
        self.motion_laser = QCheckBox("Mostrar láser al mover el Air Mouse")
        self.motion_laser.setChecked(self.settings.laser_on_air_mouse)
        self.motion_laser.setToolTip("Usa el movimiento del mando identificado. El láser se oculta tras 0,35 s sin movimiento.")
        self.motion_laser.toggled.connect(lambda enabled: self.change_setting("laser_on_air_mouse", enabled))
        toolbar = QHBoxLayout()
        toolbar.addWidget(self.mode, 1)
        toolbar.addWidget(self.live)
        toolbar.addWidget(self.stop)
        self.layout.addLayout(toolbar)
        self.layout.addWidget(self.enable_actions)
        self.layout.addWidget(self.motion_laser)
        self.active = label("", "status")
        self.layout.addWidget(self.active)

        view, block = panel()
        block.addWidget(self.preview)
        self.options = QStackedWidget()
        normal, _ = self.form()
        spot, options = self.form()
        self.choice(options, "Forma", "spot_shape", {"circle": "Circular", "rectangle": "Rectangular"})
        self.spin(options, "Diámetro", "spot_size", " px")
        self.spin(options, "Opacidad exterior", "spot_opacity", " %")
        self.spin(options, "Suavizado del borde", "spot_softness", " px")
        magnifier, options = self.form()
        self.spin(options, "Diámetro", "lens_size", " px")
        self.spin(options, "Aumento", "lens_zoom", " %")
        pointer, options = self.form()
        self.spin(options, "Tamaño", "laser_size", " px")
        self.spin(options, "Duración de la estela", "laser_trail", " ms", step=50)
        self.color(options, "Color", "laser_color")
        drawing, options = self.form()
        self.choice(options, "Estilo", "ink_shape", SHAPES)
        self.color(options, "Color", "ink_color")
        self.spin(options, "Grosor", "ink_width", " px")
        self.spin(options, "Opacidad", "ink_opacity", " %")
        for page in (normal, spot, magnifier, pointer, drawing):
            self.options.addWidget(page)
        block.addWidget(self.options)
        self.layout.addWidget(view)

        caption, controls = panel()
        controls.addWidget(label("Anotaciones y pantalla", "section"))
        drawing_buttons = QGridLayout()
        self.stroke = button("Iniciar trazo")
        self.stroke.clicked.connect(effects.toggle_stroke)
        self.freeze = button("Congelar pantalla")
        self.freeze.clicked.connect(effects.toggle_freeze)
        drawing_buttons.addWidget(self.stroke, 0, 0)
        drawing_buttons.addWidget(self.freeze, 0, 1)
        for col, (title, callback) in enumerate((("Deshacer", effects.undo), ("Rehacer", effects.redo),
                                                 ("Borrar anotaciones", effects.clear))):
            item = button(title)
            item.clicked.connect(callback)
            drawing_buttons.addWidget(item, 1, col)
        controls.addLayout(drawing_buttons)
        self.layout.addWidget(caption)

        timer_card, controls = panel()
        controls.addWidget(label("Temporizador", "section"))
        options = QFormLayout()
        self.spin(options, "Duración", "minutes", " min")
        self.spin(options, "Aviso con", "alert_seconds", " s restantes", step=5)
        controls.addLayout(options)
        row = QHBoxLayout()
        self.timer = button("Iniciar temporizador")
        self.timer.clicked.connect(effects.toggle_timer)
        for title, callback in (("Reiniciar", effects.reset_timer), ("Ocultar contador", effects.hide_timer)):
            item = button(title)
            item.clicked.connect(callback)
            row.addWidget(item)
        row.insertWidget(0, self.timer)
        controls.addLayout(row)
        self.layout.addWidget(timer_card)
        self.layout.addStretch()
        self.mode.currentIndexChanged.connect(self.preview_mode)
        self.preview_mode(self.mode.currentIndex())
        self.effects.changed.connect(self.refresh)
        self.refresh()

    def form(self):
        widget = QWidget()
        form = QFormLayout(widget)
        form.setContentsMargins(0, 4, 0, 0)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        return widget, form

    def spin(self, form, description, name, suffix, step=1):
        widget = QSpinBox()
        widget.setRange(*LIMITS[name])
        widget.setValue(getattr(self.settings, name))
        widget.setSuffix(suffix)
        widget.setSingleStep(step)
        widget.valueChanged.connect(lambda value: self.change_setting(name, value))
        self.controls[name] = widget
        form.addRow(description, widget)

    def choice(self, form, description, name, options):
        widget = QComboBox()
        for key, title in options.items():
            widget.addItem(title, key)
        widget.setCurrentIndex(widget.findData(getattr(self.settings, name)))
        widget.currentIndexChanged.connect(lambda _index: self.change_setting(name, widget.currentData()))
        form.addRow(description, widget)

    def color(self, form, description, name):
        item = button(getattr(self.settings, name).upper())

        def choose():
            value = QColorDialog.getColor(QColor(getattr(self.settings, name)), self, "Elegir color")
            if value.isValid():
                item.setText(value.name().upper())
                self.change_setting(name, value.name())

        item.clicked.connect(choose)
        form.addRow(description, item)

    def preview_mode(self, index):
        self.preview.mode = self.mode.currentData()
        self.options.setCurrentIndex(index)
        self.options.setVisible(index != 0)
        self.preview.update()

    def refresh(self):
        state = MODES[self.effects.mode]
        if self.effects.frozen:
            state += " · Pantalla congelada"
        self.active.setText(f"En pantalla · {state}")
        self.stroke.setText("Finalizar trazo" if self.effects.active_stroke else "Iniciar trazo")
        self.freeze.setText("Reanudar pantalla" if self.effects.frozen else "Congelar pantalla")
        self.timer.setText("Pausar temporizador" if self.effects.clock.started is not None else "Iniciar temporizador")
        for name, widget in self.controls.items():
            value = getattr(self.settings, name)
            if widget.value() != value:
                widget.blockSignals(True)
                widget.setValue(value)
                widget.blockSignals(False)
        self.preview.update()
