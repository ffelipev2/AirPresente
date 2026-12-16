from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QFrame, QGridLayout, QHBoxLayout,
    QHeaderView, QLabel, QPushButton, QScrollArea, QSplitter, QTableWidget,
    QTreeWidget, QVBoxLayout, QWidget,
)

from .profiles import ACTIONS
from .gestures import GESTURES, MOMENTARY, MOMENTARY_EFFECTS


THEME = """
QWidget { background: #10131e; color: #eef1ff; font: 10pt "Segoe UI"; }
QFrame#rail { background: #171b2b; border-right: 1px solid #272e45; }
QFrame#rail QLabel { background: transparent; }
QLabel#brand { color: #acb9ff; font-size: 22pt; font-weight: 700; }
QLabel#title { font-size: 23pt; font-weight: 650; }
QLabel#subtle { color: #b2bbd1; }
QLabel#status { color: #bac8ff; background: #202a4c; padding: 8px 10px; border-radius: 6px; }
QLabel#section { font-size: 13pt; font-weight: 650; }
QFrame#card { background: #171c2c; border: 1px solid #2f3851; border-radius: 10px; }
QFrame#card QLabel { background: transparent; }
QPushButton, QComboBox, QSpinBox, QListWidget {
    background: #20263a; border: 1px solid #38425f; border-radius: 6px;
    min-height: 24px; padding: 5px 10px;
}
QPushButton:hover, QComboBox:hover { background: #2f3858; }
QPushButton:focus, QComboBox:focus, QCheckBox:focus { border: 1px solid #b8c3ff; }
QPushButton:disabled { color: #79839b; background: #191e2e; border-color: #292f41; }
QPushButton#primary, QPushButton#nav:checked {
    background: #344b94; border-color: #7990f6; color: #fff;
}
QPushButton#primary:disabled { background: #262d49; color: #a0a9c9; border-color: #3a4469; }
QPushButton#nav { text-align: left; padding: 7px 10px; border-color: transparent; }
QCheckBox { spacing: 8px; }
QTreeWidget, QTableWidget {
    background: #161b2b; alternate-background-color: #1a2033;
    border: 1px solid #303a55; border-radius: 5px; gridline-color: #2a3248;
    selection-background-color: #344b80;
}
QHeaderView::section {
    background: #232b43; color: #e2e8ff; padding: 6px;
    border: 0; border-bottom: 1px solid #343d57;
}
QSplitter::handle { background: #2a3149; height: 5px; }
QScrollArea { border: 0; }
QWidget#pad { background: #1a2035; border: 2px dashed #465582; border-radius: 8px; }
QWidget#pad:focus { border: 2px solid #9caaff; }
QWidget#pad QLabel { background: transparent; }
"""


def label(text, role="subtle"):
    widget = QLabel(text)
    widget.setObjectName(role)
    widget.setWordWrap(True)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    return widget


def button(text, role=""):
    widget = QPushButton(text)
    widget.setObjectName(role)
    return widget


def panel():
    frame = QFrame()
    frame.setObjectName("card")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(16, 14, 16, 14)
    layout.setSpacing(9)
    return frame, layout


def app_icon():
    image = QPixmap(64, 64)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#344b94"))
    painter.drawRoundedRect(2, 2, 60, 60, 15, 15)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(QColor("#e4e9ff"), 3))
    painter.drawEllipse(17, 17, 30, 30)
    painter.setBrush(QColor("#e4e9ff"))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawEllipse(28, 28, 8, 8)
    painter.end()
    return QIcon(image)


class Page(QWidget):
    def __init__(self, title, subtitle):
        super().__init__()
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(22, 18, 22, 18)
        self.layout.setSpacing(10)
        self.layout.addWidget(label(title, "title"))
        self.layout.addWidget(label(subtitle))

    def scrollable(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self)
        return scroll


class DiagnosticView(Page):
    def __init__(self):
        super().__init__("Diagnóstico HID", "Identifica el control por USB o Bluetooth, o selecciona sus interfaces manualmente.")
        row = QHBoxLayout()
        self.refresh = button("Actualizar")
        self.details = button("Ver interfaz")
        self.identify = button("Identificar control")
        self.capture = button("Iniciar monitor", "primary")
        row.addWidget(self.refresh)
        row.addWidget(self.details)
        row.addWidget(self.identify)
        row.addStretch()
        row.addWidget(self.capture)
        self.layout.addLayout(row)
        self.status = label("Iniciando el inventario…", "status")
        self.layout.addWidget(self.status)
        self.direct = QCheckBox("Probar lectura HID directa para interfaces multimedia y genéricas")
        self.layout.addWidget(self.direct)

        self.devices = QTreeWidget()
        self.devices.setAccessibleName("Interfaces Raw Input")
        self.devices.setRootIsDecorated(False)
        self.devices.setUniformRowHeights(True)
        self.devices.setAlternatingRowColors(True)
        self.devices.setHeaderLabels(("Interfaz", "Tipo", "ID", "VID:PID", "Grupo / colección", "Estado"))
        header = self.devices.header()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)

        self.log = QTableWidget(0, 6)
        self.log.setAccessibleName("Eventos del control seleccionado")
        self.log.setHorizontalHeaderLabels(("Hora", "Interfaz", "Tipo", "Código", "Estado", "Detalle"))
        self.log.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.log.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.log.setAlternatingRowColors(True)
        self.log.verticalHeader().hide()
        self.log.verticalHeader().setDefaultSectionSize(26)
        for column, width in enumerate((89, 85, 95, 131, 93)):
            self.log.setColumnWidth(column, width)
        self.log.horizontalHeader().setStretchLastSection(True)

        split = QSplitter(Qt.Orientation.Vertical)
        split.addWidget(self.devices)
        split.addWidget(self.log)
        split.setSizes([185, 260])
        split.setChildrenCollapsible(False)
        self.layout.addWidget(split, 1)

        learning = QHBoxLayout()
        self.function = QComboBox()
        self.function.setAccessibleName("Función para aprender")
        for key, title in ACTIONS.items():
            self.function.addItem(title, key)
        self.gesture = QComboBox()
        self.gesture.setAccessibleName("Gesto para aprender")
        self.gesture.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.gesture.setMinimumContentsLength(13)
        for key, title in GESTURES.items():
            self.gesture.addItem(title, key)
        self.function.currentIndexChanged.connect(self.update_gestures)
        self.update_gestures()
        self.learn = button("Aprender botón")
        self.clear = button("Limpiar eventos")
        learning.addWidget(self.function, 1)
        learning.addWidget(self.gesture, 1)
        learning.addWidget(self.learn)
        learning.addWidget(self.clear)
        self.layout.addLayout(learning)
        self.learning_status = label("El aprendizaje guarda la asignación en el perfil activo.")
        self.layout.addWidget(self.learning_status)

    def update_gestures(self):
        index = self.gesture.findData(MOMENTARY)
        available = self.function.currentData() in MOMENTARY_EFFECTS
        item = self.gesture.model().item(index)
        item.setEnabled(available)
        item.setToolTip("Sustituye otros gestos de este botón. El efecto se oculta al soltarlo.")
        if not available and self.gesture.currentIndex() == index:
            self.gesture.setCurrentIndex(self.gesture.findData("single"))


REMOTE_ROWS = (
    (("Vol −", "clear"), ("Vol +", "cycle")),
    (("▲", "size_up"),),
    (("◀", "previous"), ("OK", "primary"), ("▶", "next")),
    (("▼", "size_down"),),
    (("1", "normal"), ("2", "spotlight"), ("3", "magnifier")),
    (("4", "laser"), ("5", "drawing"), ("6", "freeze")),
    (("7", "timer"), ("8", "undo"), ("9", "redo")),
)


class RemoteView(Page):
    def __init__(self, choose):
        super().__init__("Control remoto", "Selecciona un botón en el esquema para aprender su función.")
        body = QHBoxLayout()
        remote, keys = panel()
        remote.setFixedWidth(244)
        grid = QGridLayout()
        for row, items in enumerate(REMOTE_ROWS):
            for column, (text, action) in enumerate(items, start=int(len(items) == 1)):
                key = button(text)
                key.setAccessibleName(f"{text} · {ACTIONS[action]}")
                key.setToolTip(ACTIONS[action])
                key.clicked.connect(lambda checked=False, value=action: choose(value))
                grid.addWidget(key, row, column)
        keys.addLayout(grid)
        body.addWidget(remote)
        options, controls = panel()
        controls.addWidget(label("Aprendizaje de botones", "section"))
        controls.addWidget(label("Las posiciones del esquema sugieren funciones. "
                                  "El código de cada botón se obtiene al pulsarlo en el control."))
        self.function = QComboBox()
        self.function.setAccessibleName("Función para aprender desde el esquema")
        for key, title in ACTIONS.items():
            self.function.addItem(title, key)
        controls.addWidget(self.function)
        self.learn = button("Ir al aprendizaje", "primary")
        controls.addWidget(self.learn)
        self.active = label("")
        controls.addWidget(self.active)
        controls.addStretch()
        body.addWidget(options, 1)
        self.layout.addLayout(body)
        self.layout.addStretch()


class LocalTest(QWidget):
    """Focused interaction feedback. No hardware identity or key values are retained."""

    def __init__(self):
        super().__init__()
        self.setObjectName("pad")
        self.setAccessibleName("Área local de pruebas")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setMinimumHeight(128)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        self.prompt = label("Haz clic aquí y prueba el teclado, el ratón o la rueda.")
        self.prompt.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        layout.addWidget(self.prompt)

    def keyPressEvent(self, event):
        self.prompt.setText("Teclado · repetición" if event.isAutoRepeat() else "Teclado · pulsación")
        event.accept()

    def keyReleaseEvent(self, event):
        if not event.isAutoRepeat():
            self.prompt.setText("Teclado · liberación")
        event.accept()

    def mousePressEvent(self, event):
        self.setFocus()
        self.prompt.setText("Ratón · pulsación")
        event.accept()

    def mouseReleaseEvent(self, event):
        self.prompt.setText("Ratón · liberación")
        event.accept()

    def mouseMoveEvent(self, event):
        if self.hasFocus():
            position = event.position()
            self.prompt.setText(f"Ratón · x={position.x():.0f}, y={position.y():.0f}")

    def wheelEvent(self, event):
        if self.hasFocus():
            self.prompt.setText("Ratón · rueda")
            event.accept()
        else:
            event.ignore()

    def focusOutEvent(self, event):
        self.prompt.setText("Haz clic aquí y prueba el teclado, el ratón o la rueda.")
        super().focusOutEvent(event)
