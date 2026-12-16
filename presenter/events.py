from dataclasses import dataclass, field
from time import monotonic


KEYBOARD, MOUSE, HID = 1, 0, 2


@dataclass(frozen=True, slots=True)
class Device:
    handle: int
    id: str
    path: str
    name: str
    container: str
    kind: int
    page: int
    usage: int
    vid: int | None = None
    pid: int | None = None
    transport: str = ""
    physical: str = ""

    @property
    def type_name(self):
        if self.kind == HID:
            if self.page == 0x0C:
                return "Multimedia"
            return "HID"
        return {MOUSE: "Ratón", KEYBOARD: "Teclado"}.get(self.kind, "HID")


@dataclass(frozen=True, slots=True)
class Event:
    device: str
    kind: str
    code: str
    state: str
    detail: str = ""
    received: float = field(default_factory=monotonic, compare=False)
    virtual_key: int | None = None

    @property
    def can_learn(self):
        return self.state == "press" and self.kind in {"key", "mouse", "hid"}

    @property
    def signature(self):
        return self.device, self.kind, self.code


class EventDecoder:
    """Per-interface state. Each reader instance belongs to one capture thread."""

    MOUSE_BUTTONS = ("Izquierdo", "Derecho", "Central", "X1", "X2")

    def __init__(self, device):
        self.device = device
        self.keys = set()
        self.buttons = set()
        self.hid_buttons = {}
        self.last_motion = float("-inf")
        self.last_report_time = float("-inf")
        self.last_reports = {}

    def edge(self, held, kind, code, released, detail, virtual_key=None):
        if released:
            held.discard(code)
            state = "release"
        else:
            state = "repeat" if code in held else "press"
            held.add(code)
        return Event(self.device, kind, code, state, detail, virtual_key=virtual_key)

    def keyboard(self, scan, flags, vk):
        if vk == 0xFF or scan == 0xFF:
            return None
        extended = flags & 0x06
        if scan:
            code = f"SC:{extended:02X}:{scan:04X}"
        else:
            code = f"VK:{extended:02X}:{vk:04X}"
        return self.edge(self.keys, "key", code, bool(flags & 1), f"VK 0x{vk:02X}", vk)

    def mouse(self, flags, wheel, dx, dy, movement_flags):
        for index, label in enumerate(self.MOUSE_BUTTONS):
            code = f"BTN:{index + 1}"
            if flags & (1 << (index * 2)):
                yield self.edge(self.buttons, "mouse", code, False, label)
            if flags & (2 << (index * 2)):
                yield self.edge(self.buttons, "mouse", code, True, label)
        if flags & 0x0400:
            yield Event(self.device, "wheel", "VERT", "change", f"{wheel:+d}")
        if flags & 0x0800:
            yield Event(self.device, "wheel", "HORZ", "change", f"{wheel:+d}")
        now = monotonic()
        absolute = bool(movement_flags & 1)
        if (dx or dy or absolute) and now - self.last_motion >= 0.05:
            self.last_motion = now
            detail = f"x={dx}, y={dy}" if absolute else f"Δx={dx}, Δy={dy}"
            yield Event(self.device, "motion", "ABS" if absolute else "REL", "change", detail)

    def hid(self, report, usages):
        report_id = report[0]
        previous = self.hid_buttons.get(report_id, set())
        if usages is not None:
            for state, changed in (("release", previous - usages), ("press", usages - previous)):
                for page, usage in sorted(changed):
                    code = f"R{report_id:02X}:{page:04X}:{usage:04X}"
                    yield Event(self.device, "hid", code, state)
            self.hid_buttons[report_id] = usages
        cached = self.last_reports.get(report_id)
        now = monotonic()
        if (usages is None or (usages == previous and cached is not None)) and cached != report:
            if now - self.last_report_time >= 0.1:
                self.last_report_time = now
                detail = report[:64].hex(" ").upper()
                if len(report) > 64:
                    detail += " …"
                yield Event(self.device, "report", f"R{report_id:02X}", "report", detail)
        self.last_reports[report_id] = report
