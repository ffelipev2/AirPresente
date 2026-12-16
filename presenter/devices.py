"""Inventory of Raw Input collections with optional Plug and Play metadata."""

import ctypes as C
from ctypes import wintypes as W
from hashlib import sha256
from uuid import UUID

from . import win32 as api
from .events import Device, KEYBOARD, MOUSE


RIDI_PREPARSEDDATA = 0x20000005
RIDI_DEVICENAME = 0x20000007
RIDI_DEVICEINFO = 0x2000000B
ERROR_INSUFFICIENT_BUFFER = 122
CONTAINER = api.DeviceProperty("8c7ed206-3f8a-4827-b3ab-ae9e1faefc6c", 2)
DESCRIPTION = api.DeviceProperty("a45c254e-df1c-4efd-8020-67d146a850e0", 2)
FRIENDLY_NAME = api.DeviceProperty("a45c254e-df1c-4efd-8020-67d146a850e0", 14)


def raw_devices():
    count = W.UINT()
    for _ in range(4):
        if api.raw_list(None, C.byref(count), C.sizeof(api.RawDevice)) == api.UINT_MAX:
            raise C.WinError(C.get_last_error())
        if not count.value:
            return ()
        result = (api.RawDevice * count.value)()
        written = api.raw_list(result, C.byref(count), C.sizeof(api.RawDevice))
        if written != api.UINT_MAX:
            return result[:written]
        if C.get_last_error() != ERROR_INSUFFICIENT_BUFFER:
            raise C.WinError(C.get_last_error())
    raise OSError("El inventario HID cambió durante la lectura. Intenta actualizarlo.")


def path_for(handle):
    count = W.UINT()
    size = api.raw_info(handle, RIDI_DEVICENAME, None, C.byref(count))
    if size == api.UINT_MAX or not count.value:
        return ""
    buffer = C.create_unicode_buffer(count.value)
    if api.raw_info(handle, RIDI_DEVICENAME, buffer, C.byref(count)) == api.UINT_MAX:
        return ""
    return buffer.value


def get_property(inventory, info, key, expected_type):
    buffer = (C.c_ubyte * 4096)()
    kind, length = W.ULONG(), W.DWORD()
    success = api.device_property(inventory, C.byref(info), C.byref(key), C.byref(kind),
                                  buffer, len(buffer), C.byref(length), 0)
    if success and kind.value == expected_type:
        return bytes(buffer[:length.value])
    return b""


def metadata(path):
    inventory = api.create_info_list(None, None)
    if inventory == api.INVALID_HANDLE:
        return "", ""
    try:
        interface = api.InterfaceData(size=C.sizeof(api.InterfaceData))
        if not api.open_interface(inventory, path, 0, C.byref(interface)):
            return "", ""
        info = api.DevInfoData(size=C.sizeof(api.DevInfoData))
        C.set_last_error(0)
        api.interface_detail(inventory, C.byref(interface), None, 0, None, C.byref(info))
        if C.get_last_error() != ERROR_INSUFFICIENT_BUFFER:
            return "", ""
        name = get_property(inventory, info, FRIENDLY_NAME, 0x12)
        if not name:
            name = get_property(inventory, info, DESCRIPTION, 0x12)
        container = get_property(inventory, info, CONTAINER, 0x0D)
        return (name.decode("utf-16-le", errors="replace").rstrip("\0"),
                str(UUID(bytes_le=container)) if len(container) == 16 else "")
    finally:
        api.destroy_info_list(inventory)


def describe(entry, path):
    name, container = metadata(path)
    vid = pid = None
    if entry.kind in (KEYBOARD, MOUSE):
        page, usage = (1, 6) if entry.kind == KEYBOARD else (1, 2)
    else:
        info = api.RawInfo(size=C.sizeof(api.RawInfo))
        size = W.UINT(info.size)
        if api.raw_info(entry.handle, RIDI_DEVICEINFO, C.byref(info), C.byref(size)) == api.UINT_MAX:
            return None
        hid = info.data.hid
        page, usage, vid, pid = hid.page, hid.usage, hid.vid, hid.pid
    identifier = sha256(path.casefold().encode("utf-8")).hexdigest()[:16]
    return Device(entry.handle, identifier, path, name or "Dispositivo HID",
                  container, entry.kind, page, usage, vid, pid)


def enumerate_devices(previous):
    found = {}
    for entry in raw_devices():
        if not entry.handle:
            continue
        path = path_for(entry.handle)
        if not path:
            continue
        old = previous.get(entry.handle)
        device = old if old and old.path == path else describe(entry, path)
        if device is not None:
            found[entry.handle] = device
    return found
