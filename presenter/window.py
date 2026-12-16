from time import monotonic

from PySide6.QtCore import QTime, QTimer, Qt, Slot
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QButtonGroup, QFrame, QHBoxLayout, QMainWindow, QMenu, QMessageBox,
    QStackedWidget, QSystemTrayIcon, QTableWidgetItem, QTreeWidgetItem,
    QVBoxLayout, QWidget, QComboBox,
)

from .profiles import ACTIONS
from .views import DiagnosticView, LocalTest, Page, RemoteView, app_icon, button, label, panel


TYPE_NAMES = {"key": "Teclado", "mouse": "Ratón", "wheel": "Rueda",
              "motion": "Movimiento", "hid": "Uso HID", "report": "Informe HID"}
STATE_NAMES = {"press": "Pulsación", "release": "Liberación", "repeat": "Repetición",
               "change": "Cambio", "report": "Informe"}
EVENT_LIMIT = 600
ID_ROLE = Qt.ItemDataRole.UserRole


class MainWindow(QMainWindow):
    def __init__(self, app, store, source):
        super().__init__()
        self.app, self.store, self.source = app, store, source
        self.devices = {}
        self.selected = {}
        self.available = False
        self.monitoring = False
        self.epoch = 0
        self.active_devices = frozenset()
        self.failures = ()
        self.learning = None
        self.exiting = False
        self.setWindowTitle("G20 Interactive Presenter")
        self.setWindowIcon(app_icon())
        self.setMinimumSize(735, 510)
        self.resize(1080, 710)
        self._build()
        self._tray()

        self.timeout = QTimer(self)
        self.timeout.setSingleShot(True)
        self.timeout.timeout.connect(lambda: self.cancel_learning("Tiempo agotado. Vuelve a iniciar el aprendizaje."))
        escape = QAction(self)
        escape.setShortcut(QKeySequence(Qt.Key.Key_Escape))
        escape.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
        escape.triggered.connect(self.emergency_stop)
        self.addAction(escape)

        source.ready.connect(self.on_ready)
        source.inventory.connect(self.on_inventory)
        source.events.connect(self.on_events)
        source.status.connect(self.on_status)
        source.error.connect(self.on_error)
        self._update_status()

    def _build(self):
        central = QWidget()
        shell = QHBoxLayout(central)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)
        rail = QFrame()
        rail.setObjectName("rail")
        rail.setFixedWidth(178)
        menu = QVBoxLayout(rail)
        menu.setContentsMargins(12, 18, 12, 16)
        menu.setSpacing(6)
        menu.addWidget(label("G20", "brand"))
        menu.addWidget(label("Interactive Presenter"))
        menu.addSpacing(18)
        shell.addWidget(rail)
        self.pages = QStackedWidget()
        shell.addWidget(self.pages, 1)
        self.navigation = QButtonGroup(self)
        sections = ("Inicio", "Control remoto", "Modos interactivos", "Diagnóstico", "Perfiles", "Ajustes generales")
        for index, section in enumerate(sections):
            item = button(section, "nav")
            item.setCheckable(True)
            self.navigation.addButton(item, index)
            menu.addWidget(item)
        menu.addStretch()
        self.nav_status = label("")
        menu.addWidget(self.nav_status)
        self.navigation.idClicked.connect(self.show_page)

        home = Page("G20 Interactive Presenter", "Diagnóstico del control remoto para Windows.")
        card, content = panel()
        content.addWidget(label("Conexión del control", "section"))
        self.home_status = label("")
        content.addWidget(self.home_status)
        diagnose = button("Abrir diagnóstico", "primary")
        diagnose.clicked.connect(lambda: self.show_page(3))
        content.addWidget(diagnose, alignment=Qt.AlignmentFlag.AlignLeft)
        home.layout.addWidget(card)
        card, content = panel()
        content.addWidget(label("Prueba local de entrada", "section"))
        content.addWidget(label("Comprueba la interacción dentro de esta área con el ratón y el teclado."))
        self.local_test = LocalTest()
        content.addWidget(self.local_test)
        home.layout.addWidget(card)
        home.layout.addStretch()

        self.diagnostic = DiagnosticView()
        view = self.diagnostic
        view.devices.itemChanged.connect(self.on_check)
        view.refresh.clicked.connect(self.source.refresh)
        view.details.clicked.connect(self.device_details)
        view.capture.clicked.connect(self.toggle_capture)
        view.direct.toggled.connect(self.reconfigure)
        view.learn.clicked.connect(self.start_learning)
        view.clear.clicked.connect(lambda: view.log.setRowCount(0))

        self.remote = RemoteView(self.set_remote_function)
        self.remote.learn.clicked.connect(self.open_learning)
        self.remote.function.currentIndexChanged.connect(self.update_profile)
        modes = Page("Modos interactivos", "Disponibles en las siguientes fases del proyecto.")
        modes.layout.addWidget(label("Normal · Spotlight · Lupa · Láser · Dibujo · Congelar pantalla · Temporizador"))
        modes.layout.addStretch()
        profiles = Page("Perfiles", "Elige el perfil donde se guardarán los botones aprendidos.")
        self.profile_combo = QComboBox()
        self.profile_combo.setAccessibleName("Perfil activo")
        self.profile_combo.addItems(self.store.profiles)
        self.profile_combo.setCurrentText(self.store.active)
        self.profile_combo.currentTextChanged.connect(self.select_profile)
        profiles.layout.addWidget(self.profile_combo)
        self.bindings = label("")
        self.bindings.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        profiles.layout.addWidget(self.bindings)
        profiles.layout.addStretch()
        settings = Page("Ajustes generales", "El monitor solo se inicia por solicitud.")
        settings.layout.addWidget(label("Escape detiene el monitor mientras la aplicación tiene el foco. "
                                         "También puedes detenerlo desde el icono de la bandeja."))
        settings.layout.addWidget(label(f"Configuración local\n{self.store.path}"))
        if self.store.error:
            settings.layout.addWidget(label(self.store.error, "status"))
        settings.layout.addStretch()
        for page in (home, self.remote, modes, view, profiles, settings):
            self.pages.addWidget(page if page == view else page.scrollable())
        self.show_page(0)
        self.update_profile()
        self.setCentralWidget(central)

    def _tray(self):
        self.tray = QSystemTrayIcon(self.windowIcon(), self)
        self.tray.setToolTip("G20 Interactive Presenter")
        self.tray_menu = QMenu(self)
        self.tray_menu.addAction("Abrir", self.restore)
        self.tray_stop = self.tray_menu.addAction("Detener monitor", self.emergency_stop)
        self.tray_menu.addAction("Salir", self.exit)
        self.tray.setContextMenu(self.tray_menu)
        self.tray.activated.connect(self.on_tray)
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.show()

    def on_tray(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.restore()

    def restore(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def exit(self):
        self.exiting = True
        self.tray.hide()
        self.app.quit()

    def closeEvent(self, event):
        if self.exiting or not self.tray.isVisible():
            self.exit()
            event.accept()
        else:
            if self.learning is not None:
                self.cancel_learning("Aprendizaje cancelado.")
            self.hide()
            event.ignore()

    def show_page(self, index):
        if index != 3 and self.learning is not None:
            self.cancel_learning("Aprendizaje cancelado.")
        self.pages.setCurrentIndex(index)
        self.navigation.button(index).setChecked(True)

    @Slot(bool)
    def on_ready(self, available):
        self.available = available
        if not available:
            self.monitoring = False
            self.cancel_learning("Monitor detenido.")
        self._update_status()

    @Slot(object)
    def on_inventory(self, inventory):
        self.devices = {device.id: device for device in inventory}
        for identifier in self.selected.keys() & self.devices.keys():
            self.selected[identifier] = self.devices[identifier]
        tree = self.diagnostic.devices
        highlighted = tree.currentItem()
        identifier = highlighted.data(0, ID_ROLE) if highlighted else None
        tree.blockSignals(True)
        tree.clear()
        entries = list(inventory) + [device for key, device in self.selected.items() if key not in self.devices]
        for device in entries:
            connected = device.id in self.devices
            group = device.container[:8] if device.container and not device.container.startswith("00000000-0000-0000-ffff") else "—"
            item = QTreeWidgetItem((
                device.name, device.type_name, device.id[:8],
                f"{group} · {device.page:04X}:{device.usage:04X}",
                "Conectada" if connected else "Desconectada",
            ))
            item.setData(0, ID_ROLE, device.id)
            item.setToolTip(3, device.container or "Sin identificador de contenedor")
            item.setCheckState(0, Qt.CheckState.Checked if device.id in self.selected else Qt.CheckState.Unchecked)
            tree.addTopLevelItem(item)
            if device.id == identifier:
                tree.setCurrentItem(item)
        tree.blockSignals(False)
        self._update_status()

    def on_check(self, item, column):
        if column != 0:
            return
        identifier = item.data(0, ID_ROLE)
        if item.checkState(0) == Qt.CheckState.Checked:
            device = self.devices.get(identifier) or self.selected.get(identifier)
            if device is not None:
                self.selected[identifier] = device
        else:
            self.selected.pop(identifier, None)
            if identifier not in self.devices:
                self.diagnostic.devices.takeTopLevelItem(self.diagnostic.devices.indexOfTopLevelItem(item))
        self.reconfigure()

    def device_details(self):
        item = self.diagnostic.devices.currentItem()
        if item is None:
            return
        identifier = item.data(0, ID_ROLE)
        device = self.devices.get(identifier) or self.selected[identifier]
        message = QMessageBox(self)
        message.setWindowTitle("Detalles de interfaz")
        message.setTextFormat(Qt.TextFormat.PlainText)
        message.setText(device.name)
        identity = f"\nVID/PID  {device.vid:04X}/{device.pid:04X}" if device.vid is not None else ""
        message.setInformativeText(f"ID  {device.id}\nContenedor  {device.container or '—'}"
                                   f"{identity}\n\n{device.path}")
        message.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        message.exec()

    def toggle_capture(self):
        self.monitoring = not self.monitoring
        self.reconfigure()

    def reconfigure(self):
        self.epoch += 1
        self.cancel_learning()
        self.active_devices = frozenset()
        self.failures = ()
        ids = self.selected if self.monitoring else ()
        self.source.configure(self.epoch, ids, self.diagnostic.direct.isChecked())
        self._update_status()

    def emergency_stop(self):
        if self.monitoring:
            self.monitoring = False
            self.reconfigure()
        self.cancel_learning()

    @Slot(int, object, object)
    def on_status(self, epoch, active, failures):
        if epoch == self.epoch:
            self.active_devices, self.failures = active, failures
            if not active and self.learning is not None:
                self.cancel_learning("No hay una interfaz activa para aprender.")
            self._update_status()

    @Slot(str)
    def on_error(self, error):
        self.statusBar().showMessage(error, 10000)

    def _update_status(self):
        selected = len(self.selected)
        connected = len(self.devices.keys() & self.selected.keys())
        active = len(self.active_devices)
        count = len(self.devices)
        interfaces = "interfaz disponible" if count == 1 else "interfaces disponibles"
        self.home_status.setText(f"{count} {interfaces} · Conectadas {connected}/{selected} de la selección.")
        state = "Monitor detenido"
        if not self.available:
            state = "Monitor sin conexión"
        elif self.monitoring:
            state = "Monitor activo" if active else "Monitor en espera"
        self.nav_status.setText(state)
        detail = f"{state} · Conectadas {connected}/{selected} · En captura {active}"
        if self.failures:
            detail += "\n" + self.failures[0]
        view = self.diagnostic
        view.status.setText(detail)
        view.status.setToolTip("\n".join(self.failures))
        view.capture.setEnabled(self.available and (selected > 0 or self.monitoring))
        view.capture.setText("Detener monitor" if self.monitoring else "Iniciar monitor")
        view.learn.setEnabled(bool(active))
        self.tray_stop.setEnabled(self.monitoring)

    def set_remote_function(self, action):
        self.remote.function.setCurrentIndex(self.remote.function.findData(action))

    def open_learning(self):
        function = self.remote.function.currentData()
        self.diagnostic.function.setCurrentIndex(self.diagnostic.function.findData(function))
        self.show_page(3)
        if self.active_devices:
            self.start_learning()
        else:
            self.diagnostic.learning_status.setText("Selecciona las interfaces e inicia el monitor para aprender.")

    def start_learning(self):
        if self.learning is not None:
            self.cancel_learning("Aprendizaje cancelado.")
            return
        if not self.active_devices:
            return
        action = self.diagnostic.function.currentData()
        self.learning = (action, self.store.active, monotonic())
        self.timeout.start(15000)
        self.diagnostic.learn.setText("Cancelar")
        self.diagnostic.learning_status.setText(f"Pulsa el botón para «{ACTIONS[action]}» en el control.")

    def cancel_learning(self, text=""):
        if self.learning is not None:
            self.learning = None
            self.timeout.stop()
            self.diagnostic.learn.setText("Aprender botón")
        if text:
            self.diagnostic.learning_status.setText(text)

    @Slot(int, object, int)
    def on_events(self, epoch, events, dropped):
        if not self.monitoring or epoch != self.epoch:
            return
        log = self.diagnostic.log
        scroll = log.verticalScrollBar()
        follow = scroll.value() == scroll.maximum()
        log.setUpdatesEnabled(False)
        shown = events[-EVENT_LIMIT:]
        over = max(0, log.rowCount() + len(shown) - EVENT_LIMIT)
        for _ in range(over):
            log.removeRow(0)
        stamp = QTime.currentTime().toString("HH:mm:ss.zzz")
        for event in shown:
            row = log.rowCount()
            log.insertRow(row)
            values = (stamp, event.device[:8], TYPE_NAMES[event.kind], event.code,
                      STATE_NAMES[event.state], event.detail)
            for column, text in enumerate(values):
                cell = QTableWidgetItem(text)
                cell.setToolTip(event.device if column == 1 else text)
                log.setItem(row, column, cell)
        log.setUpdatesEnabled(True)
        if follow:
            log.scrollToBottom()
        if dropped:
            self.statusBar().showMessage(f"{dropped} eventos omitidos por carga del monitor.", 5000)
        if self.learning is not None:
            action, profile, started = self.learning
            for event in events:
                if event.can_learn and event.received >= started and event.device in self.active_devices:
                    self.save_binding(action, profile, event)
                    break

    def save_binding(self, action, profile, event):
        target = self.store.profiles[profile]
        old = target.bindings.copy()
        target.bind(action, event.signature)
        try:
            self.store.save()
        except OSError as exc:
            target.bindings = old
            self.cancel_learning(f"No se pudo guardar la asignación. {exc}")
        else:
            self.cancel_learning(f"Guardado en «{profile}» · {event.device[:8]} · {event.code}")
            self.update_profile()

    def select_profile(self, name):
        old = self.store.active
        self.store.active = name
        try:
            self.store.save()
        except OSError as exc:
            self.store.active = old
            self.profile_combo.blockSignals(True)
            self.profile_combo.setCurrentText(old)
            self.profile_combo.blockSignals(False)
            self.on_error(str(exc))
        self.update_profile()

    def update_profile(self):
        if not hasattr(self, "bindings"):
            return
        profile = self.store.current
        lines = [f"{ACTIONS[action]} · {key[0][:8]} · {key[2]}"
                 for key, action in profile.bindings.items()]
        self.bindings.setText("\n".join(lines) or "Aún no hay botones aprendidos en este perfil.")
        action = self.remote.function.currentData()
        count = list(profile.bindings.values()).count(action)
        self.remote.active.setText(f"{profile.name} · {count} botones aprendidos para esta función.")
