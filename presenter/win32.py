"""Minimal, explicitly typed Win32 ABI for the input worker."""

import ctypes as C
from ctypes import wintypes as W
from uuid import UUID

P = C.c_void_p
UINT_MAX = 0xFFFFFFFF
PRESENTER_INPUT_TAG = 0x47323041
INVALID_HANDLE = P(-1).value
WNDPROC = C.WINFUNCTYPE(W.LPARAM, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
ULONG_PTR = W.WPARAM


class Guid(C.Structure):
    _fields_ = [("data1", W.DWORD), ("data2", W.WORD), ("data3", W.WORD),
                ("data4", C.c_ubyte * 8)]


class DeviceProperty(C.Structure):
    _fields_ = [("guid", Guid), ("pid", W.DWORD)]

    def __init__(self, guid, pid):
        super().__init__(Guid.from_buffer_copy(UUID(guid).bytes_le), pid)


class InterfaceData(C.Structure):
    _fields_ = [("size", W.DWORD), ("guid", Guid), ("flags", W.DWORD), ("reserved", ULONG_PTR)]


class DevInfoData(C.Structure):
    _fields_ = [("size", W.DWORD), ("guid", Guid), ("node", W.DWORD), ("reserved", ULONG_PTR)]


class WindowClass(C.Structure):
    _fields_ = [
        ("style", W.UINT), ("proc", WNDPROC), ("cls_extra", C.c_int), ("wnd_extra", C.c_int),
        ("instance", W.HINSTANCE), ("icon", W.HICON), ("cursor", W.HANDLE),
        ("background", W.HBRUSH), ("menu", W.LPCWSTR), ("name", W.LPCWSTR),
    ]


class Message(C.Structure):
    _fields_ = [("hwnd", W.HWND), ("message", W.UINT), ("wparam", W.WPARAM),
                ("lparam", W.LPARAM), ("time", W.DWORD), ("point", W.POINT),
                ("private", W.DWORD)]


class RawRegistration(C.Structure):
    _fields_ = [("page", W.USHORT), ("usage", W.USHORT), ("flags", W.DWORD), ("target", W.HWND)]


class RawDevice(C.Structure):
    _fields_ = [("handle", W.HANDLE), ("kind", W.DWORD)]


class RawHidInfo(C.Structure):
    _fields_ = [("vid", W.DWORD), ("pid", W.DWORD), ("version", W.DWORD),
                ("page", W.USHORT), ("usage", W.USHORT)]


class RawInfoUnion(C.Union):
    _fields_ = [("hid", RawHidInfo), ("storage", W.DWORD * 6)]


class RawInfo(C.Structure):
    _fields_ = [("size", W.DWORD), ("kind", W.DWORD), ("data", RawInfoUnion)]


class RawHeader(C.Structure):
    _fields_ = [("kind", W.DWORD), ("size", W.DWORD), ("device", W.HANDLE),
                ("wparam", W.WPARAM)]


class RawKeyboard(C.Structure):
    _fields_ = [("scan", W.USHORT), ("flags", W.USHORT), ("reserved", W.USHORT),
                ("vk", W.USHORT), ("message", W.UINT), ("extra", W.ULONG)]


class MouseButtons(C.Structure):
    _fields_ = [("flags", W.USHORT), ("wheel", W.SHORT)]


class MouseButtonUnion(C.Union):
    _fields_ = [("combined", W.ULONG), ("buttons", MouseButtons)]


class RawMouse(C.Structure):
    _fields_ = [("movement", W.USHORT), ("state", MouseButtonUnion),
                ("raw_buttons", W.ULONG), ("dx", W.LONG), ("dy", W.LONG), ("extra", W.ULONG)]


class RawHid(C.Structure):
    _fields_ = [("length", W.DWORD), ("count", W.DWORD)]


class UsageAndPage(C.Structure):
    _fields_ = [("usage", W.USHORT), ("page", W.USHORT)]


class HidCaps(C.Structure):
    _fields_ = [("usage", W.USHORT), ("page", W.USHORT), ("input_length", W.USHORT),
                ("output_length", W.USHORT), ("feature_length", W.USHORT),
                ("reserved", W.USHORT * 17), ("link_nodes", W.USHORT),
                ("input_button_caps", W.USHORT), ("input_value_caps", W.USHORT),
                ("input_data_indices", W.USHORT), ("output_button_caps", W.USHORT),
                ("output_value_caps", W.USHORT), ("output_data_indices", W.USHORT),
                ("feature_button_caps", W.USHORT), ("feature_value_caps", W.USHORT),
                ("feature_data_indices", W.USHORT)]


class Overlapped(C.Structure):
    _fields_ = [("internal", ULONG_PTR), ("internal_high", ULONG_PTR),
                ("offset", W.DWORD), ("offset_high", W.DWORD), ("event", W.HANDLE)]


def bind(library, name, result, *arguments):
    function = getattr(library, name)
    function.restype, function.argtypes = result, arguments
    return function


user32 = C.WinDLL("user32", use_last_error=True)
kernel32 = C.WinDLL("kernel32", use_last_error=True)
setupapi = C.WinDLL("setupapi", use_last_error=True)
cfgmgr = C.WinDLL("cfgmgr32")
hid = C.WinDLL("hid")

module_handle = bind(kernel32, "GetModuleHandleW", W.HMODULE, W.LPCWSTR)
register_class = bind(user32, "RegisterClassW", W.ATOM, P)
unregister_class = bind(user32, "UnregisterClassW", W.BOOL, W.LPCWSTR, W.HINSTANCE)
create_window = bind(user32, "CreateWindowExW", W.HWND, W.DWORD, W.LPCWSTR, W.LPCWSTR,
                     W.DWORD, C.c_int, C.c_int, C.c_int, C.c_int,
                     W.HWND, W.HMENU, W.HINSTANCE, P)
destroy_window = bind(user32, "DestroyWindow", W.BOOL, W.HWND)
default_window_proc = bind(user32, "DefWindowProcW", W.LPARAM, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
post_message = bind(user32, "PostMessageW", W.BOOL, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
get_message = bind(user32, "GetMessageW", C.c_int, P, W.HWND, W.UINT, W.UINT)
dispatch_message = bind(user32, "DispatchMessageW", W.LPARAM, P)
post_quit_message = bind(user32, "PostQuitMessage", None, C.c_int)
set_timer = bind(user32, "SetTimer", ULONG_PTR, W.HWND, ULONG_PTR, W.UINT, P)
kill_timer = bind(user32, "KillTimer", W.BOOL, W.HWND, ULONG_PTR)
raw_list = bind(user32, "GetRawInputDeviceList", W.UINT, P, P, W.UINT)
raw_info = bind(user32, "GetRawInputDeviceInfoW", W.UINT, W.HANDLE, W.UINT, P, P)
raw_data = bind(user32, "GetRawInputData", W.UINT, W.HANDLE, W.UINT, P, P, W.UINT)
raw_register = bind(user32, "RegisterRawInputDevices", W.BOOL, P, W.UINT, W.UINT)

create_info_list = bind(setupapi, "SetupDiCreateDeviceInfoList", W.HANDLE, P, W.HWND)
destroy_info_list = bind(setupapi, "SetupDiDestroyDeviceInfoList", W.BOOL, W.HANDLE)
open_interface = bind(setupapi, "SetupDiOpenDeviceInterfaceW", W.BOOL, W.HANDLE, W.LPCWSTR, W.DWORD, P)
interface_detail = bind(setupapi, "SetupDiGetDeviceInterfaceDetailW", W.BOOL,
                        W.HANDLE, P, P, W.DWORD, P, P)
device_property = bind(setupapi, "SetupDiGetDevicePropertyW", W.BOOL,
                       W.HANDLE, P, P, P, P, W.DWORD, P, W.DWORD)
get_parent_node = bind(cfgmgr, "CM_Get_Parent", W.ULONG, P, W.DWORD, W.ULONG)
get_instance_id = bind(cfgmgr, "CM_Get_Device_IDW", W.ULONG, W.DWORD, W.LPWSTR, W.ULONG, W.ULONG)

max_usage_list = bind(hid, "HidP_MaxUsageListLength", W.ULONG, C.c_int, W.USHORT, P)
get_usages = bind(hid, "HidP_GetUsagesEx", W.LONG, C.c_int, W.USHORT, P, P, P, P, W.ULONG)
get_hid_caps = bind(hid, "HidP_GetCaps", W.LONG, P, P)
get_hid_descriptor = bind(hid, "HidD_GetPreparsedData", C.c_ubyte, W.HANDLE, P)
free_hid_descriptor = bind(hid, "HidD_FreePreparsedData", C.c_ubyte, P)
open_file = bind(kernel32, "CreateFileW", W.HANDLE, W.LPCWSTR, W.DWORD,
                 W.DWORD, P, W.DWORD, W.DWORD, W.HANDLE)
close_handle = bind(kernel32, "CloseHandle", W.BOOL, W.HANDLE)
create_event = bind(kernel32, "CreateEventW", W.HANDLE, P, W.BOOL, W.BOOL, W.LPCWSTR)
read_file = bind(kernel32, "ReadFile", W.BOOL, W.HANDLE, P, W.DWORD, P, P)
get_result = bind(kernel32, "GetOverlappedResult", W.BOOL, W.HANDLE, P, P, W.BOOL)
cancel_io = bind(kernel32, "CancelIoEx", W.BOOL, W.HANDLE, P)
