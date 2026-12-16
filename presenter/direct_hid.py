"""Optional read-only input for explicitly selected generic HID collections."""

import ctypes as C
from ctypes import wintypes as W

from . import win32 as api


class DirectHid:
    def __init__(self, path):
        self.handle = None
        self.descriptor = api.P()
        self.io = api.Overlapped()
        self.pending = False
        try:
            handle = api.open_file(path, 0x80000000, 3, None, 3, 0x40000000, None)
            if handle == api.INVALID_HANDLE:
                raise C.WinError(C.get_last_error())
            self.handle = handle
            if not api.get_hid_descriptor(handle, C.byref(self.descriptor)):
                raise OSError("Descriptor HID inaccesible.")
            caps = api.HidCaps()
            if api.get_hid_caps(self.descriptor, C.byref(caps)) < 0 or not caps.input_length:
                raise OSError("La colección carece de informes de entrada.")
            self.buffer = C.create_string_buffer(caps.input_length)
            self.io.event = api.create_event(None, True, False, None)
            if not self.io.event:
                raise C.WinError(C.get_last_error())
        except OSError:
            self.close()
            raise

    def reports(self):
        for _ in range(24):
            count = W.DWORD()
            if self.pending:
                complete = api.get_result(self.handle, C.byref(self.io), C.byref(count), False)
                if not complete and C.get_last_error() == 996:  # ERROR_IO_INCOMPLETE
                    return
                self.pending = False
            else:
                complete = api.read_file(self.handle, self.buffer, len(self.buffer), C.byref(count),
                                         C.byref(self.io))
                if not complete and C.get_last_error() == 997:  # ERROR_IO_PENDING
                    self.pending = True
                    return
            if not complete:
                raise C.WinError(C.get_last_error())
            if count.value:
                yield self.buffer.raw[:count.value]

    def close(self):
        if self.pending:
            api.cancel_io(self.handle, C.byref(self.io))
            count = W.DWORD()
            api.get_result(self.handle, C.byref(self.io), C.byref(count), True)
            self.pending = False
        if self.io.event:
            api.close_handle(self.io.event)
            self.io.event = None
        if self.descriptor:
            api.free_hid_descriptor(self.descriptor)
            self.descriptor = api.P()
        if self.handle:
            api.close_handle(self.handle)
            self.handle = None
