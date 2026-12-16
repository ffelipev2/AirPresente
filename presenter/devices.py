"""Inventory of Raw Input collections with optional Plug and Play metadata."""

import ctypes as C
from ctypes import wintypes as W
from hashlib import sha256
import re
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
HARDWARE_IDS = api.DeviceProperty("a45c254e-df1c-4efd-8020-67d146a850e0", 3)
PRODUCT_ID = re.compile(r"VID(?:_|&(?:0001|0002))([0-9A-F]{4})[&_]+PID[_&]([0-9A-F]{4})")
BLUETOOTH_BUSES = {"BTHENUM", "BTHLE", "BTHLEDEVICE", "BTHLEENUM", "BTHHFENUM"}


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


def ancestry(node):
    current = W.DWORD(node)
    for _ in range(20):
        value = C.create_unicode_buffer(512)
        if api.get_instance_id(current, value, len(value), 0) != 0:
            return
        yield value.value.upper()
        if api.get_parent_node(C.byref(current), current, 0) != 0:
            return


def classify(nodes):
    """Look for Bluetooth before USB since a Bluetooth radio can itself be USB."""
    wireless = [node for node in nodes if node.partition("\\")[0] in BLUETOOTH_BUSES]
    if wireless:
        physical = next((node for node in wireless if node.split("\\")[1].startswith("DEV_")), "")
        return "bluetooth", physical
    usb = [node for node in nodes if node.startswith("USB\\VID_")]
    if usb:
        physical = next((node for node in usb if "&MI_" not in node.split("\\")[1]), "")
        return "usb", physical
    return "", ""


def product_codes(identifiers):
    for identifier in identifiers:
        match = PRODUCT_ID.search(identifier.upper())
        if match:
            return tuple(int(value, 16) for value in match.groups())
    return None, None


def metadata(path):
    missing = ("", "", "", "", None, None)
    inventory = api.create_info_list(None, None)
    if inventory == api.INVALID_HANDLE:
        return missing
    try:
        interface = api.InterfaceData(size=C.sizeof(api.InterfaceData))
        if not api.open_interface(inventory, path, 0, C.byref(interface)):
            return missing
        info = api.DevInfoData(size=C.sizeof(api.DevInfoData))
        C.set_last_error(0)
        api.interface_detail(inventory, C.byref(interface), None, 0, None, C.byref(info))
        if C.get_last_error() != ERROR_INSUFFICIENT_BUFFER:
            return missing
        name = get_property(inventory, info, FRIENDLY_NAME, 0x12)
        if not name:
            name = get_property(inventory, info, DESCRIPTION, 0x12)
        container = get_property(inventory, info, CONTAINER, 0x0D)
        hardware = get_property(inventory, info, HARDWARE_IDS, 0x2012)
        nodes = tuple(ancestry(info.node))
        transport, physical = classify(nodes)
        vid, pid = product_codes([*hardware.decode("utf-16-le", errors="replace").split("\0"),
                                  *nodes[:1], physical])
        physical_id = sha256(physical.encode("utf-8")).hexdigest()[:16] if physical else ""
        return (name.decode("utf-16-le", errors="replace").rstrip("\0"),
                str(UUID(bytes_le=container)) if len(container) == 16 else "",
                transport, physical_id, vid, pid)
    finally:
        api.destroy_info_list(inventory)


def describe(entry, path):
    name, container, transport, physical, vid, pid = metadata(path)
    if entry.kind in (KEYBOARD, MOUSE):
        page, usage = (1, 6) if entry.kind == KEYBOARD else (1, 2)
    else:
        info = api.RawInfo(size=C.sizeof(api.RawInfo))
        size = W.UINT(info.size)
        if api.raw_info(entry.handle, RIDI_DEVICEINFO, C.byref(info), C.byref(size)) == api.UINT_MAX:
            return None
        hid = info.data.hid
        page, usage = hid.page, hid.usage
        if hid.vid or hid.pid:
            vid, pid = hid.vid, hid.pid
    identifier = sha256(path.casefold().encode("utf-8")).hexdigest()[:16]
    return Device(entry.handle, identifier, path, name or "Dispositivo HID",
                  container, entry.kind, page, usage, vid, pid, transport, physical)


def enumerate_devices(previous):
    found = {}
    for entry in raw_devices():
        if not entry.handle:
            continue
        path = path_for(entry.handle)
        if not path:
            continue
        old = previous.get(entry.handle)
        # SetupAPI can lag behind Raw Input while a newly connected device installs.
        device = old if old and old.path == path and old.transport else describe(entry, path)
        if device is not None:
            found[entry.handle] = device
    return found
