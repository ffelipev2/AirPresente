from copy import deepcopy
import json
from pathlib import Path
from time import monotonic

from PySide6.QtCore import QTime, QTimer, Qt, Slot
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QDialog, QFileDialog, QFrame, QHBoxLayout,
    QInputDialog, QListWidget, QListWidgetItem, QMainWindow, QMenu, QMessageBox,
    QStackedWidget, QSystemTrayIcon, QTableWidgetItem, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from .gestures import GESTURES, MOMENTARY, GestureRouter
from .identification import RemoteIdentity, RemoteInterface, TRANSPORTS, group_id, hex_id
from .overlay import Effects
from .presentation_view import PresentationView
from .profiles import ACTIONS, Profile, write_json
from .views import DiagnosticView, LocalTest, Page, RemoteView, app_icon, button, label, panel
from .win_desktop import navigate, set_startup, startup_enabled
from .wizard import IdentificationWizard


TYPE_NAMES = {"key": "Teclado", "mouse": "Ratón", "wheel": "Rueda",
              "motion": "Movimiento", "hid": "Uso HID", "report": "Informe HID"}
STATE_NAMES = {"press": "Pulsación", "release": "Liberación", "repeat": "Repetición",
               "change": "Cambio", "report": "Informe"}
EVENT_LIMIT = 600
ID_ROLE = Qt.ItemDataRole.UserRole


class MainWindow(QMainWindow):
    def __init__(self, app, store, source, *, resume_preferences=True):
        super().__init__()
        self.app, self.store, self.source = app, store, source
        self.devices = {}
        self.selected = {}
        self.excluded_known = set()
        self.available = False
        self.monitoring = False
        self.epoch = 0
        self.active_devices = frozenset()
        self.failures = ()
        self.learning = None
        self.actions_enabled = False
        self.resume_actions = resume_preferences and self.store.preferences.actions_enabled
        self.recent_actions = {}
        self.settings_dirty = False
        self.exiting = False
        self.effects = Effects(app, store.effects, self)
        self.effects.escape_pressed.connect(self.emergency_stop)
        self.effects.error.connect(self.on_error)
        self.router = GestureRouter(self.run_action, self.effects.set_momentary_mode)
        self.gesture_timer = QTimer(self, interval=25)
        self.gesture_timer.timeout.connect(self.advance_gestures)
        self.settings_timer = QTimer(self, singleShot=True, interval=400)
        self.settings_timer.timeout.connect(self.save_settings)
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
        preview = button("Probar efectos")
        preview.clicked.connect(lambda: self.show_page(2))
        content.addWidget(preview, alignment=Qt.AlignmentFlag.AlignLeft)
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
        view.identify.clicked.connect(self.identify_remote)
        view.capture.clicked.connect(self.toggle_capture)
        view.direct.setChecked(self.store.preferences.direct_hid)
        view.direct.toggled.connect(self.change_direct_hid)
        view.learn.clicked.connect(self.start_learning)
        view.clear.clicked.connect(lambda: view.log.setRowCount(0))

        self.remote = RemoteView(self.set_remote_function)
        self.remote.learn.clicked.connect(self.open_learning)
        self.remote.function.currentIndexChanged.connect(self.update_profile)
        modes = PresentationView(self.effects, self.change_effect_setting, self.store.preferences.preview_mode)
        self.presentation = modes
        modes.enable_actions.setChecked(self.resume_actions)
        modes.enable_actions.setToolTip("La activación se recupera al abrir AirPresente con un mando identificado.")
        modes.enable_actions.toggled.connect(self.set_actions_enabled)
        modes.mode.currentIndexChanged.connect(self.save_preview_mode)
        modes.stop.clicked.connect(self.reset_gestures)
        profiles = Page("Perfiles", "Elige el perfil donde se guardarán los botones aprendidos.")
        self.profile_combo = QComboBox()
        self.profile_combo.setAccessibleName("Perfil activo")
        self.profile_combo.addItems(self.store.profiles)
        self.profile_combo.setCurrentText(self.store.active)
        self.profile_combo.currentTextChanged.connect(self.select_profile)
        profiles.layout.addWidget(self.profile_combo)
        profile_tools = QHBoxLayout()
        for title, callback in (("Nuevo", self.new_profile), ("Renombrar", self.rename_profile),
                                ("Duplicar", self.duplicate_profile), ("Importar", self.import_profile),
                                ("Exportar", self.export_profile)):
            item = button(title)
            item.clicked.connect(callback)
            profile_tools.addWidget(item)
        profiles.layout.addLayout(profile_tools)
        self.navigation_style = QComboBox()
        self.navigation_style.setAccessibleName("Tipo de navegación del perfil")
        self.navigation_style.addItem("Navegar con Re Pág / Av Pág", "slides")
        self.navigation_style.addItem("Navegar por el historial del navegador", "browser")
        self.navigation_style.currentIndexChanged.connect(self.change_navigation)
        profiles.layout.addWidget(self.navigation_style)
        self.bindings = QListWidget()
        self.bindings.setAccessibleName("Asignaciones guardadas")
        self.bindings.setMinimumHeight(140)
        profiles.layout.addWidget(self.bindings)
        remove = button("Quitar asignación")
        remove.clicked.connect(self.remove_binding)
        profiles.layout.addWidget(remove, alignment=Qt.AlignmentFlag.AlignLeft)
        profiles.layout.addStretch()
        settings = Page("Ajustes generales", "Inicio, bandeja y detención de emergencia.")
        settings.layout.addWidget(label("Escape oculta los efectos activos y detiene la captura. "
                                         "También puedes detener el monitor desde el icono de la bandeja."))
        settings.layout.addWidget(label("AirPresente guarda automáticamente el perfil, los botones, "
                                         "los ajustes de efectos y las preferencias de conexión en este equipo."))
        self.startup = QCheckBox("Iniciar AirPresente en la bandeja al entrar en Windows")
        try:
            self.startup.setChecked(startup_enabled())
        except OSError as error:
            self.startup.setEnabled(False)
            self.startup.setToolTip(str(error))
        self.startup.toggled.connect(self.change_startup)
        settings.layout.addWidget(self.startup)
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
        self.effects.stop()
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
            self.set_actions_enabled(False, remember=False)
            self.cancel_learning("Monitor detenido.")
        elif self.try_resume_actions():
            return
        self._update_status()

    @Slot(object)
    def on_inventory(self, inventory):
        self.devices = {device.id: device for device in inventory}
        added = False
        known = {}
        for device in inventory:
            if self.is_remembered(device):
                known[device.id] = device
                if device.id not in self.selected and device.id not in self.excluded_known:
                    self.selected[device.id] = device
                    added = True
            if device.id in self.selected:
                self.selected[device.id] = device
        self.render_inventory(known)
        if self.try_resume_actions():
            return
        if added and self.monitoring:
            self.reconfigure()
        else:
            self._update_status()

    def is_remembered(self, device):
        remote = self.store.remotes.get((device.transport, group_id(device)))
        return remote is not None and remote.matches(device)

    def try_resume_actions(self):
        if (not self.resume_actions or not self.available
                or not self.devices.keys() & self.selected.keys()
                or not all(self.is_remembered(device) for device in self.selected.values())):
            return False
        self.resume_actions = False
        self.set_actions_enabled(True, remember=False)
        return True

    def render_inventory(self, known):
        tree = self.diagnostic.devices
        highlighted = tree.currentItem()
        identifier = highlighted.data(0, ID_ROLE) if highlighted else None
        tree.blockSignals(True)
        tree.clear()
        entries = list(self.devices.values()) + [
            device for key, device in self.selected.items() if key not in self.devices
        ]
        for device in entries:
            connected = device.id in self.devices
            identity = group_id(device)
            namespace, _, group = identity.partition(":")
            group_text = group[:8] if namespace != "interface" else "—"
            state = "Desconectada"
            if connected:
                state = "Reconocida" if device.id in known else "Conectada"
            item = QTreeWidgetItem((
                device.name, device.type_name, device.id[:8], f"{hex_id(device.vid)}:{hex_id(device.pid)}",
                f"{group_text} · {device.page:04X}:{device.usage:04X}", state,
            ))
            item.setData(0, ID_ROLE, device.id)
            item.setToolTip(2, device.id)
            item.setToolTip(4, f"{TRANSPORTS.get(device.transport, 'Transporte sin identificar')} · {identity}")
            item.setCheckState(0, Qt.CheckState.Checked if device.id in self.selected else Qt.CheckState.Unchecked)
            tree.addTopLevelItem(item)
            if device.id == identifier:
                tree.setCurrentItem(item)
        tree.blockSignals(False)

    def identify_remote(self):
        previous = self.monitoring
        previous_actions = self.actions_enabled
        previous_resume = self.resume_actions
        self.resume_actions = False
        if previous:
            self.stop_presentation(remember=False)
        wizard = IdentificationWizard(self.source, self)
        accepted = wizard.exec() == QDialog.DialogCode.Accepted
        devices = wizard.result_devices
        wizard.deleteLater()
        if accepted:
            try:
                self.remember_remote(devices)
            except OSError as exc:
                QMessageBox.warning(self, "No se pudo guardar el control", str(exc))
                accepted = False
        if not accepted:
            self.resume_actions = previous_resume
            if previous and self.available:
                self.monitoring = True
                self.set_actions_enabled(previous_actions, remember=False)
                self.reconfigure()
            else:
                self.try_resume_actions()
            return
        self.set_actions_enabled(False)
        self.diagnostic.log.setRowCount(0)
        self.monitoring = False
        self.on_inventory(tuple(self.devices.values()))
        self.monitoring = self.available
        self.reconfigure()
        self.diagnostic.learning_status.setText(
            "Pulsa los botones físicos uno a uno. Para guardar una asignación, elige una función "
            "y pulsa «Aprender botón» antes de presionarlo."
        )

    def remember_remote(self, devices):
        first = devices[0]
        remote = RemoteIdentity(first.transport, group_id(first),
                                tuple(RemoteInterface.from_device(device) for device in devices))
        key = (remote.transport, remote.group)
        old = self.store.remotes.get(key)
        self.store.remotes[key] = remote
        try:
            self.store.save()
        except OSError:
            if old is None:
                self.store.remotes.pop(key)
            else:
                self.store.remotes[key] = old
            raise
        self.selected = {device.id: device for device in devices}
        self.excluded_known.update(device.id for device in self.devices.values() if self.is_remembered(device))
        self.excluded_known.difference_update(self.selected)

    def on_check(self, item, column):
        if column != 0:
            return
        identifier = item.data(0, ID_ROLE)
        if item.checkState(0) == Qt.CheckState.Checked:
            self.excluded_known.discard(identifier)
            device = self.devices.get(identifier) or self.selected.get(identifier)
            if device is not None:
                self.selected[identifier] = device
        else:
            self.excluded_known.add(identifier)
            self.selected.pop(identifier, None)
            if identifier not in self.devices:
                self.diagnostic.devices.takeTopLevelItem(self.diagnostic.devices.indexOfTopLevelItem(item))
        if not self.try_resume_actions():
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
        message.setInformativeText(f"ID  {device.id}\nContenedor  {device.container or '—'}"
                                   f"\nGrupo  {group_id(device)}"
                                   f"\nTransporte  {TRANSPORTS.get(device.transport, '—')}"
                                   f"\nVID/PID  {hex_id(device.vid)}/{hex_id(device.pid)}"
                                   f"\nUsage Page / Usage  {device.page:04X}/{device.usage:04X}"
                                   f"\n\n{device.path}")
        message.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        message.exec()

    def toggle_capture(self):
        self.monitoring = not self.monitoring
        if not self.monitoring:
            self.set_actions_enabled(False)
        self.reconfigure()

    def reconfigure(self):
        self.epoch += 1
        self.cancel_learning()
        self.reset_gestures()
        self.active_devices = frozenset()
        self.failures = ()
        ids = self.selected if self.monitoring else ()
        self.source.configure(self.epoch, ids, self.diagnostic.direct.isChecked())
        self._update_status()

    def emergency_stop(self):
        self.stop_presentation(remember=True)

    def stop_presentation(self, *, remember):
        self.effects.stop()
        self.set_actions_enabled(False, remember=remember)
        if self.monitoring:
            self.monitoring = False
            self.reconfigure()
        self.cancel_learning()

    @Slot(int, object, object)
    def on_status(self, epoch, active, failures):
        if epoch == self.epoch:
            if self.active_devices - active:
                self.reset_gestures()
            self.active_devices, self.failures = active, failures
            if not active:
                self.reset_gestures()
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
        view.identify.setEnabled(self.available)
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
        self.reset_gestures()
        action = self.diagnostic.function.currentData()
        gesture = self.diagnostic.gesture.currentData()
        self.learning = (action, gesture, self.store.active, monotonic())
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
        events = tuple(event for event in events if event.device in self.selected)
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
            self.reset_gestures()
            self.statusBar().showMessage(f"{dropped} eventos omitidos por carga del monitor.", 5000)
        if self.learning is not None:
            action, gesture, profile, started = self.learning
            for event in events:
                if event.can_learn and event.received >= started and event.device in self.active_devices:
                    self.save_binding(action, profile, event, gesture)
                    break
        elif self.actions_enabled:
            for event in events:
                if event.device in self.active_devices:
                    self.router.feed(event, self.store.current.actions_for(event.signature))
            if self.router.pending and not self.gesture_timer.isActive():
                self.gesture_timer.start()

    def save_binding(self, action, profile, event, gesture="single"):
        target = self.store.profiles[profile]
        old = target.bindings.copy(), target.extra_bindings.copy()
        target.bind(action, event.signature, gesture)
        try:
            self.store.save()
        except OSError as exc:
            target.bindings, target.extra_bindings = old
            self.cancel_learning(f"No se pudo guardar la asignación. {exc}")
        else:
            suffix = " · Mantén pulsado para mostrar y suelta para ocultar." if gesture == MOMENTARY else ""
            self.cancel_learning(f"Guardado en «{profile}» · {event.device[:8]} · {event.code}{suffix}")
            self.update_profile()

    def select_profile(self, name):
        if name not in self.store.profiles:
            return
        self.cancel_learning()
        self.reset_gestures()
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
        self.navigation_style.blockSignals(True)
        self.navigation_style.setCurrentIndex(self.navigation_style.findData(profile.navigation))
        self.navigation_style.blockSignals(False)
        self.bindings.clear()
        entries = list(profile.entries())
        for key, gesture, action in entries:
            item = QListWidgetItem(f"{ACTIONS[action]} · {GESTURES[gesture]} · {key[0][:8]} · {key[2]}")
            item.setData(ID_ROLE, (key, gesture))
            self.bindings.addItem(item)
        action = self.remote.function.currentData()
        count = sum(bound == action for _, _, bound in entries)
        self.remote.active.setText(f"{profile.name} · {count} botones aprendidos para esta función.")

    def change_effect_setting(self, name, value):
        setattr(self.store.effects, name, value)
        self.settings_dirty = True
        self.settings_timer.start()
        self.effects.refresh_visibility()

    def change_direct_hid(self, enabled):
        self.save_preference("direct_hid", enabled)
        self.reconfigure()

    def save_preview_mode(self):
        self.save_preference("preview_mode", self.presentation.mode.currentData())

    def save_preference(self, name, value):
        if getattr(self.store.preferences, name) != value:
            setattr(self.store.preferences, name, value)
            self.settings_dirty = True
            self.save_settings()

    @Slot()
    def save_settings(self):
        if not self.settings_dirty:
            return
        try:
            self.store.save()
        except OSError as exc:
            self.on_error(f"No se pudieron guardar los ajustes. {exc}")
        else:
            self.settings_dirty = False

    def change_startup(self, enabled):
        try:
            set_startup(enabled)
        except OSError as exc:
            self.startup.blockSignals(True)
            self.startup.setChecked(not enabled)
            self.startup.blockSignals(False)
            self.on_error(str(exc))

    def set_actions_enabled(self, enabled, *, remember=True):
        if enabled and (not self.available or not self.selected):
            self.on_error("Identifica o selecciona las interfaces del mando en Diagnóstico.")
            enabled = False
        if remember:
            self.resume_actions = False
            self.save_preference("actions_enabled", enabled)
        self.actions_enabled = enabled
        self.presentation.enable_actions.blockSignals(True)
        self.presentation.enable_actions.setChecked(enabled or self.resume_actions)
        self.presentation.enable_actions.blockSignals(False)
        self.reset_gestures()
        if enabled and not self.monitoring:
            self.monitoring = True
            self.reconfigure()

    def reset_gestures(self):
        self.router.clear()
        self.gesture_timer.stop()
        self.recent_actions.clear()

    def advance_gestures(self):
        self.router.advance(monotonic())
        if not self.router.pending:
            self.gesture_timer.stop()

    def run_action(self, action, event):
        if not self.actions_enabled or self.learning is not None:
            return
        device = self.devices.get(event.device)
        if device is None or event.device not in self.active_devices:
            return
        key = (group_id(device), action)
        now = monotonic()
        last = self.recent_actions.get(key)
        if last is not None and last[0] != event.device and now - last[1] < 0.075:
            return
        self.recent_actions[key] = (event.device, now)
        effects = self.effects
        if action in {"next", "previous"}:
            direction = 1 if action == "next" else -1
            if not navigate(direction, self.store.current.navigation, event.virtual_key):
                self.on_error("Windows no pudo aplicar la navegación con el foco o las teclas actuales.")
        elif action in {"normal", "spotlight", "magnifier", "laser", "drawing"}:
            effects.set_mode(action)
        elif action in {"size_up", "size_down"}:
            defaults = self.store.effects.as_json()
            effects.resize_effect(1 if action == "size_up" else -1)
            if defaults != self.store.effects.as_json():
                self.settings_dirty = True
                self.settings_timer.start()
        elif action == "primary":
            if effects.mode == "drawing" or effects.frozen:
                effects.toggle_stroke()
            elif effects.mode == "normal":
                effects.set_mode("spotlight")
            else:
                effects.set_mode("normal")
        else:
            callbacks = {"cycle": effects.cycle, "clear": effects.clear, "freeze": effects.toggle_freeze,
                         "timer": effects.toggle_timer, "timer_reset": effects.reset_timer,
                         "undo": effects.undo, "redo": effects.redo}
            callback = callbacks.get(action)
            if callback:
                callback()

    def profile_name(self, prompt, initial=""):
        name, accepted = QInputDialog.getText(self, prompt, "Nombre del perfil", text=initial)
        if not accepted:
            return None
        name = name.strip()
        if not name or len(name) > 80 or name in self.store.profiles:
            self.on_error("Elige un nombre de perfil único de 1 a 80 caracteres.")
            return None
        return name

    def install_profile(self, profile, replace_name=None):
        old_profiles, old_active = self.store.profiles.copy(), self.store.active
        if replace_name is not None:
            self.store.profiles.pop(replace_name)
        self.store.profiles[profile.name] = profile
        self.store.active = profile.name
        try:
            self.store.save()
        except OSError as exc:
            self.store.profiles, self.store.active = old_profiles, old_active
            self.on_error(str(exc))
            return
        self.cancel_learning()
        self.reset_gestures()
        self.profile_combo.blockSignals(True)
        self.profile_combo.clear()
        self.profile_combo.addItems(self.store.profiles)
        self.profile_combo.setCurrentText(profile.name)
        self.profile_combo.blockSignals(False)
        self.update_profile()

    def new_profile(self):
        name = self.profile_name("Crear perfil")
        if name:
            self.install_profile(Profile(name))

    def rename_profile(self):
        old = self.store.current
        name = self.profile_name("Renombrar perfil", old.name)
        if name:
            profile = deepcopy(old)
            profile.name = name
            self.install_profile(profile, old.name)

    def duplicate_profile(self):
        name = self.profile_name("Duplicar perfil", self.store.active + " (copia)")
        if name:
            profile = deepcopy(self.store.current)
            profile.name = name
            self.install_profile(profile)

    def import_profile(self):
        path, _ = QFileDialog.getOpenFileName(self, "Importar perfil", "", "Perfil JSON (*.json)")
        if not path:
            return
        try:
            profile = Profile.from_json(json.loads(Path(path).read_text(encoding="utf-8-sig")))
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
            self.on_error(f"No se pudo importar el perfil. {exc}")
            return
        if profile.name in self.store.profiles:
            name = self.profile_name("Guardar perfil importado con otro nombre", profile.name + " (importado)")
            if not name:
                return
            profile.name = name
        self.install_profile(profile)

    def export_profile(self):
        path, _ = QFileDialog.getSaveFileName(self, "Exportar perfil", self.store.active + ".json",
                                              "Perfil JSON (*.json)")
        if not path:
            return
        try:
            write_json(path, self.store.current.as_json())
        except OSError as exc:
            self.on_error(f"No se pudo exportar el perfil. {exc}")

    def remove_binding(self):
        item = self.bindings.currentItem()
        if item is None:
            return
        key, gesture = item.data(ID_ROLE)
        profile = deepcopy(self.store.current)
        if gesture == "single":
            profile.bindings.pop(tuple(key))
        else:
            profile.extra_bindings.pop((*key, gesture))
        self.install_profile(profile)

    def change_navigation(self):
        profile = deepcopy(self.store.current)
        profile.navigation = self.navigation_style.currentData()
        self.install_profile(profile)
        self.update_profile()
