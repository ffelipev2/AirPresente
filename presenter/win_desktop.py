"""Win32 screen sampling and navigation for the current interactive desktop."""

import ctypes as C
from ctypes import wintypes as W
from pathlib import Path
import subprocess
import sys
import winreg

from PySide6.QtGui import QImage

from .win32 import bind, user32, ULONG_PTR, P, PRESENTER_INPUT_TAG


class KeyboardInput(C.Structure):
    _fields_ = [("vk", W.WORD), ("scan", W.WORD), ("flags", W.DWORD),
                ("time", W.DWORD), ("extra", ULONG_PTR)]


class MouseInput(C.Structure):
    _fields_ = [("x", W.LONG), ("y", W.LONG), ("data", W.DWORD), ("flags", W.DWORD),
                ("time", W.DWORD), ("extra", ULONG_PTR)]


class InputPayload(C.Union):
    _fields_ = [("keyboard", KeyboardInput), ("mouse", MouseInput)]


class Input(C.Structure):
    _fields_ = [("kind", W.DWORD), ("payload", InputPayload)]


class MonitorInfo(C.Structure):
    _fields_ = [("size", W.DWORD), ("monitor", W.RECT), ("work", W.RECT),
                ("flags", W.DWORD), ("name", W.WCHAR * 32)]


class BitmapInfo(C.Structure):
    _fields_ = [("size", W.DWORD), ("width", W.LONG), ("height", W.LONG),
                ("planes", W.WORD), ("bit_count", W.WORD), ("compression", W.DWORD),
                ("image_size", W.DWORD), ("x_ppm", W.LONG), ("y_ppm", W.LONG),
                ("colors_used", W.DWORD), ("colors_important", W.DWORD)]


gdi = C.WinDLL("gdi32", use_last_error=True)
dwm = C.WinDLL("dwmapi")
async_key = bind(user32, "GetAsyncKeyState", W.SHORT, C.c_int)
send_input = bind(user32, "SendInput", W.UINT, W.UINT, P, C.c_int)
physical_cursor = bind(user32, "GetPhysicalCursorPos", W.BOOL, P)
monitor_info = bind(user32, "GetMonitorInfoW", W.BOOL, W.HANDLE, P)
enumerate_monitors = bind(user32, "EnumDisplayMonitors", W.BOOL, W.HDC, P, P, W.LPARAM)
get_window_style = bind(user32, "GetWindowLongW", W.LONG, W.HWND, C.c_int)
set_window_style = bind(user32, "SetWindowLongW", W.LONG, W.HWND, C.c_int, W.LONG)
set_window_pos = bind(user32, "SetWindowPos", W.BOOL, W.HWND, W.HWND, C.c_int,
                      C.c_int, C.c_int, C.c_int, W.UINT)
set_display_affinity = bind(user32, "SetWindowDisplayAffinity", W.BOOL, W.HWND, W.DWORD)
get_dc = bind(user32, "GetDC", W.HDC, W.HWND)
release_dc = bind(user32, "ReleaseDC", C.c_int, W.HWND, W.HDC)
create_dc = bind(gdi, "CreateCompatibleDC", W.HDC, W.HDC)
delete_dc = bind(gdi, "DeleteDC", W.BOOL, W.HDC)
create_bitmap = bind(gdi, "CreateDIBSection", W.HANDLE, W.HDC, P, W.UINT, P, W.HANDLE, W.DWORD)
select_object = bind(gdi, "SelectObject", W.HANDLE, W.HDC, W.HANDLE)
delete_object = bind(gdi, "DeleteObject", W.BOOL, W.HANDLE)
blit = bind(gdi, "BitBlt", W.BOOL, W.HDC, C.c_int, C.c_int, C.c_int, C.c_int,
            W.HDC, C.c_int, C.c_int, W.DWORD)
gdi_flush = bind(gdi, "GdiFlush", W.BOOL)
flush_desktop = bind(dwm, "DwmFlush", W.LONG)
FOREGROUND_MODIFIERS = (0x10, 0x11, 0x12, 0x5B, 0x5C)
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "G20InteractivePresenter"


def key_held(code):
    return bool(async_key(code) & 0x8000)


def set_overlay_style(hwnd):
    extended = get_window_style(hwnd, -20)
    set_window_style(hwnd, -20, extended | 0x08000000 | 0x00000020)
    # Apply the extended style without activating, moving, or resizing the window.
    set_window_pos(hwnd, None, 0, 0, 0, 0, 0x37)


def exclude_overlay_from_capture(hwnd):
    if sys.getwindowsversion().build < 19041:
        return False
    return bool(set_display_affinity(hwnd, 0x11))


def navigate(direction, layout, original_vk=None):
    previous = direction < 0
    if layout == "browser":
        keys = (0x12, 0x25 if previous else 0x27)
        if original_vk == (0xA6 if previous else 0xA7):
            return True
    else:
        keys = (0x21 if previous else 0x22,)
        native = (0x21, 0x25, 0x26, 0x08) if previous else (0x22, 0x27, 0x28, 0x20, 0x0D)
        if original_vk in native:
            return True
    if any(key_held(key) for key in (*FOREGROUND_MODIFIERS, *keys)):
        return False

    def event(vk, released):
        extended = 1 if vk in (0x21, 0x22, 0x25, 0x27) else 0
        return Input(1, InputPayload(
            keyboard=KeyboardInput(vk, 0, extended | (2 if released else 0), 0, PRESENTER_INPUT_TAG)
        ))

    events = [event(key, False) for key in keys] + [event(key, True) for key in reversed(keys)]
    packet = (Input * len(events))(*events)
    written = send_input(len(packet), packet, C.sizeof(Input))
    if 0 < written < len(events):
        # Try to release any modifier/key already sent if Windows accepted only part of the batch.
        cleanup = (Input * len(keys))(*(event(key, True) for key in reversed(keys)))
        send_input(len(cleanup), cleanup, C.sizeof(Input))
    return written == len(events)


def cursor_pixels():
    point = W.POINT()
    if physical_cursor(C.byref(point)):
        return point.x, point.y
    return None


def monitor_rectangles():
    monitors = {}
    callback_type = C.WINFUNCTYPE(W.BOOL, W.HANDLE, W.HDC, P, W.LPARAM)

    @callback_type
    def visit(monitor, _dc, _rect, _context):
        info = MonitorInfo(size=C.sizeof(MonitorInfo))
        if monitor_info(monitor, C.byref(info)):
            rect = info.monitor
            monitors[info.name.casefold()] = (rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top)
        return True

    enumerate_monitors(None, None, visit, 0)
    return monitors


def capture_pixels(x, y, width, height):
    """Read a bounded desktop region without CAPTUREBLT (layered overlays)."""
    if width <= 0 or height <= 0:
        return QImage()
    desktop = get_dc(None)
    if not desktop:
        return QImage()
    memory = bitmap = previous = None
    try:
        memory = create_dc(desktop)
        if not memory:
            return QImage()
        info = BitmapInfo(C.sizeof(BitmapInfo), width, -height, 1, 32)
        pixels = P()
        bitmap = create_bitmap(desktop, C.byref(info), 0, C.byref(pixels), None, 0)
        if not bitmap or not pixels:
            return QImage()
        previous = select_object(memory, bitmap)
        if not previous or not blit(memory, 0, 0, width, height, desktop, x, y, 0x00CC0020):
            return QImage()
        gdi_flush()
        data = C.string_at(pixels, width * height * 4)
        return QImage(data, width, height, width * 4, QImage.Format.Format_RGB32).copy()
    finally:
        if previous:
            select_object(memory, previous)
        if bitmap:
            delete_object(bitmap)
        if memory:
            delete_dc(memory)
        release_dc(None, desktop)


def startup_enabled():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            return bool(winreg.QueryValueEx(key, RUN_NAME)[0])
    except FileNotFoundError:
        return False


def set_startup(enabled):
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            args = [sys.executable]
            if not getattr(sys, "frozen", False):
                pythonw = Path(sys.executable).with_name("pythonw.exe")
                args = [str(pythonw if pythonw.exists() else Path(sys.executable)),
                        str(Path(__file__).resolve().parents[1] / "main.py")]
            winreg.SetValueEx(key, RUN_NAME, 0, winreg.REG_SZ, subprocess.list2cmdline([*args, "--tray"]))
        else:
            try:
                winreg.DeleteValue(key, RUN_NAME)
            except FileNotFoundError:
                pass
