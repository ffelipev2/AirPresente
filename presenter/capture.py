"""Raw Input ownership and HID decoding on a dedicated Win32 message thread."""

import ctypes as C
from ctypes import wintypes as W
from collections import deque
from threading import Event as ThreadEvent, Thread
from uuid import uuid4

from PySide6.QtCore import QObject, Signal

from . import win32 as api
from .devices import RIDI_PREPARSEDDATA, enumerate_devices
from .direct_hid import DirectHid
from .events import HID, KEYBOARD, MOUSE, EventDecoder


WM_DESTROY = 0x0002
WM_CLOSE = 0x0010
WM_INPUT_DEVICE_CHANGE = 0x00FE
WM_INPUT = 0x00FF
WM_TIMER = 0x0113
WM_CONFIGURE = 0x8001
WM_REFRESH = 0x8002
WM_SNAPSHOT = 0x8003
RID_INPUT = 0x10000003
RID_HEADER = 0x10000005
RIDEV_REMOVE = 0x0001
RIDEV_INPUTSINK = 0x0100
RIDEV_DEVNOTIFY = 0x2000
HEADER_SIZE = C.sizeof(api.RawHeader)


class HidParser:
    def __init__(self, handle, descriptor=None):
        self.buffer = None
        self.capacity = 0
        if descriptor is not None:
            self.prepare(descriptor)
            return
        size = W.UINT()
        result = api.raw_info(handle, RIDI_PREPARSEDDATA, None, C.byref(size))
        if result == api.UINT_MAX or not size.value:
            return
        self.buffer = C.create_string_buffer(size.value)
        result = api.raw_info(handle, RIDI_PREPARSEDDATA, self.buffer, C.byref(size))
        if result == api.UINT_MAX:
            self.buffer = None
            return
        self.prepare(self.buffer)

    def prepare(self, descriptor):
        self.descriptor = descriptor
        self.capacity = api.max_usage_list(0, 0, descriptor)
        if self.capacity:
            self.usages = (api.UsageAndPage * self.capacity)()

    def parse(self, report):
        if not self.capacity:
            return None
        length = W.ULONG(self.capacity)
        status = api.get_usages(0, 0, self.usages, C.byref(length), self.descriptor,
                                report, len(report))
        if status < 0:
            return None
        return {(value.page, value.usage) for value in self.usages[:length.value]}


class Capture(QObject):
    inventory = Signal(object)
    snapshot_ready = Signal(int, object)
    events = Signal(int, object, int)
    status = Signal(int, object, object)
    error = Signal(str)
    ready = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._hwnd = None
        self._stopping = ThreadEvent()
        self._configuration = (0, frozenset(), False)
        self._epoch = 0
        self._devices = {}
        self._registered = set()
        self._sources = {}
        self._direct = {}
        self._pending = deque(maxlen=1000)
        self._dropped = 0
        self._last_status = None
        self._thread = Thread(target=self._run, name="Win32 Raw Input", daemon=True)

    def start(self):
        self._thread.start()

    def configure(self, epoch, identifiers, direct=False):
        self._configuration = (epoch, frozenset(identifiers), direct)
        if self._hwnd:
            api.post_message(self._hwnd, WM_CONFIGURE, 0, 0)

    def refresh(self):
        if self._hwnd:
            api.post_message(self._hwnd, WM_REFRESH, 0, 0)

    def snapshot(self, request):
        if self._hwnd:
            api.post_message(self._hwnd, WM_SNAPSHOT, request, 0)

    def close(self):
        self._stopping.set()
        if self._hwnd:
            api.post_message(self._hwnd, WM_CLOSE, 0, 0)
        if self._thread.is_alive():
            self._thread.join(timeout=3)

    def _run(self):
        instance = api.module_handle(None)
        name = f"G20-RawInput-{uuid4()}"
        callback = api.WNDPROC(self._proc)
        wc = api.WindowClass(proc=callback, instance=instance, name=name)
        registered = api.register_class(C.byref(wc))
        try:
            if not registered:
                raise C.WinError(C.get_last_error())
            hwnd = api.create_window(0, name, name, 0, 0, 0, 0, 0, api.P(-3), None, instance, None)
            if not hwnd:
                raise C.WinError(C.get_last_error())
            self._hwnd = hwnd
            if not api.set_timer(hwnd, 1, 1500, None) or not api.set_timer(hwnd, 2, 40, None):
                raise C.WinError(C.get_last_error())
            if self._stopping.is_set():
                return
            self.ready.emit(True)
            self._refresh(initial=True)
            message = api.Message()
            while True:
                result = api.get_message(C.byref(message), None, 0, 0)
                if result == 0:
                    break
                if result < 0:
                    raise C.WinError(C.get_last_error())
                api.dispatch_message(C.byref(message))
        except OSError as exc:
            self.error.emit(f"Error de Raw Input: {exc}")
        finally:
            if self._hwnd:
                api.destroy_window(self._hwnd)
            if registered:
                api.unregister_class(name, instance)
            self.ready.emit(False)

    def _proc(self, hwnd, message, wparam, lparam):
        try:
            if message == WM_INPUT:
                self._read(lparam)
            elif message == WM_DESTROY:
                for usage in self._registered:
                    self._register(usage, None)
                self._registered.clear()
                self._sources.clear()
                self._close_direct()
                api.kill_timer(hwnd, 1)
                api.kill_timer(hwnd, 2)
                self._hwnd = None
                api.post_quit_message(0)
                return 0
            elif message in (WM_REFRESH, WM_INPUT_DEVICE_CHANGE) or (message == WM_TIMER and wparam == 1):
                if message == WM_INPUT_DEVICE_CHANGE and wparam == 2:
                    removed = api.P(lparam).value
                    self._sources.pop(removed, None)
                    self._devices.pop(removed, None)
                    self._refresh(initial=True)
                else:
                    self._refresh()
                return 0
            elif message == WM_CONFIGURE:
                self._apply_configuration()
                return 0
            elif message == WM_SNAPSHOT:
                self._refresh()
                self.snapshot_ready.emit(wparam, tuple(self._devices.values()))
                return 0
            elif message == WM_TIMER and wparam == 2:
                self._read_direct()
                self._flush()
                return 0
        except (OSError, ValueError) as exc:
            self.error.emit(f"Error de captura: {exc}")
        # Foreground WM_INPUT needs DefWindowProc to perform Windows cleanup.
        return api.default_window_proc(hwnd, message, wparam, lparam)

    def _refresh(self, initial=False):
        devices = enumerate_devices(self._devices)
        if devices != self._devices or initial:
            self._devices = devices
            ordered = sorted(devices.values(), key=lambda device: (device.name.casefold(), device.id))
            self.inventory.emit(tuple(ordered))
        self._apply_configuration()

    def _register(self, usage, hwnd):
        flags = (RIDEV_INPUTSINK | RIDEV_DEVNOTIFY) if hwnd else RIDEV_REMOVE
        entry = api.RawRegistration(*usage, flags, hwnd)
        return api.raw_register(C.byref(entry), 1, C.sizeof(entry))

    def _apply_configuration(self):
        epoch, identifiers, direct = self._configuration
        if epoch != self._epoch:
            self._epoch = epoch
            self._pending.clear()
            self._dropped = 0
            self._sources.clear()
            self._close_direct()
        selected = {handle: device for handle, device in self._devices.items()
                    if device.id in identifiers}
        direct_devices = {handle: device for handle, device in selected.items()
                          if direct and device.kind == HID}
        failures = [
            f"Sin colección Raw Input registrable · {device.id[:8]}"
            for handle, device in selected.items()
            if handle not in direct_devices and (
                not device.page or not device.usage or device.kind not in (KEYBOARD, MOUSE, HID)
            )
        ]
        selected = {handle: device for handle, device in selected.items()
                    if handle not in direct_devices and device.page and device.usage
                    and device.kind in (KEYBOARD, MOUSE, HID)}
        usages = {(device.page, device.usage) for device in selected.values()}
        for usage in self._registered - usages:
            if self._register(usage, None):
                self._registered.remove(usage)
            else:
                failures.append(f"Baja {usage[0]:04X}:{usage[1]:04X} ({C.get_last_error()})")
        for usage in usages - self._registered:
            if self._register(usage, self._hwnd):
                self._registered.add(usage)
            else:
                failures.append(f"Alta {usage[0]:04X}:{usage[1]:04X} ({C.get_last_error()})")
        sources = {}
        for handle, device in selected.items():
            if (device.page, device.usage) in self._registered:
                current = self._sources.get(handle)
                if not current or current[0] != device:
                    parser = HidParser(handle) if device.kind == HID else None
                    current = (device, EventDecoder(device.id), parser)
                sources[handle] = current
        self._sources = sources
        for handle in tuple(self._direct):
            if direct_devices.get(handle) != self._direct[handle][0]:
                self._direct.pop(handle)[1].close()
        for handle, device in direct_devices.items():
            if handle in self._direct:
                continue
            try:
                reader = DirectHid(device.path)
            except OSError as exc:
                failures.append(f"HID directo {device.id[:8]} · {exc}")
            else:
                self._direct[handle] = (device, reader, EventDecoder(device.id),
                                        HidParser(None, reader.descriptor))
        active = {device.id for device, _, _ in sources.values()}
        active.update(entry[0].id for entry in self._direct.values())
        result = (epoch, frozenset(active), tuple(failures))
        if result != self._last_status:
            self._last_status = result
            self.status.emit(*result)

    def _close_direct(self):
        for _, reader, _, _ in self._direct.values():
            reader.close()
        self._direct.clear()

    def _read_direct(self):
        if self._epoch != self._configuration[0] or self._stopping.is_set():
            return
        for handle, (device, reader, decoder, parser) in tuple(self._direct.items()):
            try:
                for report in reader.reports():
                    for event in decoder.hid(report, parser.parse(report)):
                        self._queue(event)
            except OSError as exc:
                self._direct.pop(handle)[1].close()
                self.error.emit(f"HID directo {device.id[:8]} · {exc}")
                self._refresh()

    def _queue(self, event):
        if event is not None:
            if len(self._pending) == self._pending.maxlen:
                self._dropped += 1
            self._pending.append(event)

    def _flush(self):
        if self._pending:
            self.events.emit(self._epoch, tuple(self._pending), self._dropped)
            self._pending.clear()
            self._dropped = 0

    def _read(self, packet):
        if not self._sources or self._epoch != self._configuration[0] or self._stopping.is_set():
            return
        header = api.RawHeader()
        available = W.UINT(HEADER_SIZE)
        if api.raw_data(packet, RID_HEADER, C.byref(header), C.byref(available), HEADER_SIZE) != HEADER_SIZE:
            return
        source = self._sources.get(header.device)
        if source is None or not HEADER_SIZE <= header.size <= 1024 * 1024:
            return
        device, decoder, parser = source
        if header.kind != device.kind:
            return
        buffer = C.create_string_buffer(header.size)
        available = W.UINT(header.size)
        if api.raw_data(packet, RID_INPUT, buffer, C.byref(available), HEADER_SIZE) != header.size:
            return
        payload = buffer.raw[HEADER_SIZE:]
        self._decode(decoder, header.kind, parser, payload)

    def _decode(self, decoder, kind, parser, payload):
        if kind == KEYBOARD and len(payload) >= C.sizeof(api.RawKeyboard):
            key = api.RawKeyboard.from_buffer_copy(payload)
            if key.extra != api.PRESENTER_INPUT_TAG:
                self._queue(decoder.keyboard(key.scan, key.flags, key.vk))
        elif kind == MOUSE and len(payload) >= C.sizeof(api.RawMouse):
            mouse = api.RawMouse.from_buffer_copy(payload)
            buttons = mouse.state.buttons
            for event in decoder.mouse(buttons.flags, buttons.wheel, mouse.dx, mouse.dy, mouse.movement):
                self._queue(event)
        elif kind == HID and len(payload) >= C.sizeof(api.RawHid):
            layout = api.RawHid.from_buffer_copy(payload)
            start = C.sizeof(layout)
            end = start + layout.length * layout.count
            if layout.length and end <= len(payload):
                for offset in range(start, end, layout.length):
                    report = payload[offset:offset + layout.length]
                    for event in decoder.hid(report, parser.parse(report)):
                        self._queue(event)
