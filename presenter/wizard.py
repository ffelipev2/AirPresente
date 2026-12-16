"""Interactive before/after inventory for a USB receiver or Bluetooth HID."""

from itertools import count

from PySide6.QtCore import QTimer, Slot
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QHBoxLayout, QHeaderView, QTableWidget,
    QTableWidgetItem, QVBoxLayout,
)

from .identification import TRANSPORTS, hex_id, new_groups
from .views import button, label


REQUESTS = count(1)
DISCONNECT = {
    "usb": "Desconecta el receptor USB del control y deja conectados tu teclado y ratón habituales.",
    "bluetooth": "Apaga el control o desconéctalo en la configuración Bluetooth de Windows. "
                 "Deja el receptor USB del control desconectado.",
}
CONNECT = {
    "usb": "Conecta ahora el receptor USB del control y enciende el mando.",
    "bluetooth": "Enciende el control y conéctalo por Bluetooth. Si es la primera vez, "
                 "emparéjalo desde la configuración de Windows.",
}


class IdentificationWizard(QDialog):
    def __init__(self, source, parent):
        super().__init__(parent)
        self.source = source
        self.baseline = None
        self.candidates = {}
        self.request = None
        self.stable = False
        self.result_devices = ()
        self.setWindowTitle("Identificar control remoto")
        self.resize(830, 460)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)
        layout.addWidget(label("Identificar control remoto", "title"))
        self.transport = QComboBox()
        self.transport.setAccessibleName("Tipo de conexión")
        for value, title in TRANSPORTS.items():
            self.transport.addItem(title, value)
        layout.addWidget(self.transport)
        self.instructions = label("")
        layout.addWidget(self.instructions)
        self.summary = label("", "status")
        layout.addWidget(self.summary)
        self.group = QComboBox()
        self.group.setAccessibleName("Grupo físico detectado")
        layout.addWidget(self.group)

        self.table = QTableWidget(0, 6)
        self.table.setAccessibleName("Interfaces nuevas del grupo")
        self.table.setHorizontalHeaderLabels(("Interfaz", "VID", "PID", "ID", "Usage Page", "Usage"))
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().hide()
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.table, 1)

        controls = QHBoxLayout()
        self.restart = button("Reiniciar")
        cancel = button("Cancelar")
        self.advance = button("Registrar inventario", "primary")
        self.advance.setAutoDefault(False)
        controls.addWidget(self.restart)
        controls.addStretch()
        controls.addWidget(cancel)
        controls.addWidget(self.advance)
        layout.addLayout(controls)

        self.settle = QTimer(self, singleShot=True, interval=2000)
        self.settle.timeout.connect(self.mark_stable)
        self.deadline = QTimer(self, singleShot=True, interval=6000)
        self.deadline.timeout.connect(self.snapshot_timeout)
        self.transport.currentIndexChanged.connect(self.show_disconnect)
        self.group.currentIndexChanged.connect(self.show_group)
        self.restart.clicked.connect(self.reset)
        cancel.clicked.connect(self.reject)
        self.advance.clicked.connect(self.take_snapshot)
        self.source.inventory.connect(self.observe)
        self.source.snapshot_ready.connect(self.on_snapshot)
        self.reset()

    @property
    def transport_id(self):
        return self.transport.currentData()

    def show_disconnect(self):
        self.instructions.setText(DISCONNECT[self.transport_id])

    def reset(self):
        self.request = None
        self.deadline.stop()
        self.settle.stop()
        self.baseline = None
        self.candidates = {}
        self.stable = False
        self.transport.setEnabled(True)
        self.restart.setEnabled(False)
        self.group.clear()
        self.group.setEnabled(False)
        self.table.setRowCount(0)
        self.show_disconnect()
        self.summary.setText("Registra las interfaces presentes después de desconectar el control.")
        self.advance.setText("Registrar inventario")
        self.advance.setEnabled(True)

    def take_snapshot(self):
        self.request = next(REQUESTS)
        self.deadline.start()
        self.transport.setEnabled(False)
        self.advance.setEnabled(False)
        self.summary.setText("Consultando el inventario HID de Windows…")
        self.source.snapshot(self.request)

    def snapshot_timeout(self):
        self.request = None
        self.transport.setEnabled(self.baseline is None)
        self.summary.setText("Windows no devolvió el inventario. Vuelve a intentarlo.")
        self.update_advance()

    @Slot(int, object)
    def on_snapshot(self, request, inventory):
        if request != self.request:
            return
        self.request = None
        self.deadline.stop()
        if self.baseline is None:
            self.baseline = frozenset(device.id for device in inventory)
            self.restart.setEnabled(True)
            self.advance.setText("Guardar e iniciar monitor")
            self.instructions.setText(CONNECT[self.transport_id] + " El asistente detectará las interfaces nuevas.")
            self.summary.setText(f"Inventario inicial: {len(self.baseline)} interfaces. Esperando la conexión…")
            return
        candidates = new_groups(self.baseline, inventory, self.transport_id)
        if candidates != self.candidates:
            self.set_candidates(candidates)
            return
        devices = candidates.get(self.group.currentData(), ())
        if devices:
            self.result_devices = devices
            self.accept()

    @Slot(object)
    def observe(self, inventory):
        if self.baseline is not None and self.request is None:
            candidates = new_groups(self.baseline, inventory, self.transport_id)
            if candidates != self.candidates:
                self.set_candidates(candidates)

    def set_candidates(self, candidates):
        previous = self.group.currentData()
        self.candidates = candidates
        self.stable = False
        self.group.blockSignals(True)
        self.group.clear()
        if len(candidates) > 1:
            self.group.addItem("Elige el grupo del control", None)
        for index, (identity, devices) in enumerate(candidates.items(), start=1):
            device = next((entry for entry in devices if entry.vid is not None), devices[0])
            self.group.addItem(
                f"Grupo {index} · {hex_id(device.vid)}:{hex_id(device.pid)} · {device.name}", identity
            )
        if len(candidates) > 1:
            self.group.setCurrentIndex(max(0, self.group.findData(previous)))
        self.group.setEnabled(len(candidates) > 1)
        self.group.blockSignals(False)
        self.show_group()
        self.settle.stop()
        if candidates:
            self.instructions.setText("Comprueba que las interfaces detectadas pertenezcan al control.")
            self.summary.setText("Windows está terminando de enumerar las interfaces nuevas…")
            self.settle.start()
        else:
            self.instructions.setText(CONNECT[self.transport_id])
            self.summary.setText("Esperando interfaces nuevas de este tipo de conexión. "
                                 "Si el control ya estaba conectado, reinicia y desconéctalo primero.")

    def mark_stable(self):
        self.stable = True
        if len(self.candidates) > 1:
            self.summary.setText("Aparecieron varios grupos. Selecciona el que corresponde al control.")
        else:
            self.summary.setText("Grupo detectado y preseleccionado. Revisa las interfaces antes de iniciar el monitor.")
        self.update_advance()

    def show_group(self):
        devices = self.candidates.get(self.group.currentData(), ())
        self.table.setRowCount(len(devices))
        for row, device in enumerate(devices):
            values = (device.name, hex_id(device.vid), hex_id(device.pid), device.id,
                      hex_id(device.page), hex_id(device.usage))
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setToolTip(device.path if column == 3 else value)
                self.table.setItem(row, column, item)
        self.update_advance()

    def update_advance(self):
        self.advance.setEnabled(self.request is None and (
            self.baseline is None or (self.stable and self.group.currentData() in self.candidates)
        ))
