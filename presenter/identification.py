"""Compare HID inventories and remember only explicitly confirmed instances."""

from dataclasses import asdict, dataclass

from .events import HID, KEYBOARD, MOUSE


TRANSPORTS = {"usb": "Receptor USB", "bluetooth": "Bluetooth"}
SYSTEM_CONTAINERS = {
    "",
    "00000000-0000-0000-0000-000000000000",
    "00000000-0000-0000-ffff-ffffffffffff",
}


def group_id(device):
    if device.physical:
        return f"pnp:{device.physical}"
    if device.container not in SYSTEM_CONTAINERS:
        return f"container:{device.container}"
    return f"interface:{device.id}"


def new_groups(baseline, inventory, transport):
    groups = {}
    for device in inventory:
        if (device.id not in baseline and device.transport == transport
                and device.kind in (KEYBOARD, MOUSE, HID)):
            groups.setdefault(group_id(device), []).append(device)
    return {
        identity: tuple(sorted(devices, key=lambda device: (device.kind, device.page, device.usage, device.id)))
        for identity, devices in sorted(groups.items())
    }


def hex_id(value):
    return f"{value:04X}" if value is not None else "—"


@dataclass(frozen=True, slots=True)
class RemoteInterface:
    id: str
    kind: int
    vid: int | None
    pid: int | None
    page: int
    usage: int

    @classmethod
    def from_device(cls, device):
        return cls(device.id, device.kind, device.vid, device.pid, device.page, device.usage)

    @classmethod
    def from_json(cls, data):
        interface = cls(**data)
        identifiers = (interface.vid, interface.pid)
        usages = (interface.page, interface.usage)
        if (not isinstance(interface.id, str) or not interface.id
                or interface.kind not in (KEYBOARD, MOUSE, HID)
                or any(type(value) is not int or not 0 <= value <= 0xFFFF for value in usages)
                or any(value is not None and (type(value) is not int or not 0 <= value <= 0xFFFF)
                       for value in identifiers)):
            raise ValueError("Identificación de interfaz inválida.")
        return interface


@dataclass(frozen=True, slots=True)
class RemoteIdentity:
    transport: str
    group: str
    interfaces: tuple[RemoteInterface, ...]

    def matches(self, device):
        return (device.transport == self.transport and group_id(device) == self.group
                and RemoteInterface.from_device(device) in self.interfaces)

    def as_json(self):
        return {"transport": self.transport, "group": self.group,
                "interfaces": [asdict(interface) for interface in self.interfaces]}

    @classmethod
    def from_json(cls, data):
        transport, group, interfaces = data["transport"], data["group"], data["interfaces"]
        if (transport not in TRANSPORTS or not isinstance(group, str) or not group
                or not isinstance(interfaces, list) or not interfaces):
            raise ValueError("Identificación de control inválida.")
        return cls(transport, group, tuple(RemoteInterface.from_json(value) for value in interfaces))
