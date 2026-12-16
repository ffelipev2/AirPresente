from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from presenter.events import Device, HID, KEYBOARD, MOUSE
from presenter.identification import RemoteIdentity, RemoteInterface, group_id, new_groups
from presenter.profiles import ProfileStore


def interface(identifier, kind=HID, transport="usb", physical="receiver"):
    return Device(1, identifier, f"path:{identifier}", identifier, "", kind,
                  1, 6, 0x1234, 0x5678, transport, physical)


class IdentificationTests(unittest.TestCase):
    def test_only_added_interfaces_on_matching_transport_are_grouped(self):
        keyboard = interface("work-key", KEYBOARD, physical="work-keyboard")
        mouse = interface("work-mouse", MOUSE, physical="work-mouse")
        remote_key = interface("remote-key", KEYBOARD)
        remote_mouse = interface("remote-mouse", MOUSE)
        remote_hid = interface("remote-hid")
        bluetooth = interface("wireless", transport="bluetooth")
        same_model = interface("other-receiver", physical="other-receiver")
        baseline = {keyboard.id, mouse.id}
        inventory = (keyboard, mouse, remote_key, remote_mouse, remote_hid, bluetooth, same_model)
        groups = new_groups(baseline, inventory, "usb")
        self.assertEqual({device.id for device in groups["pnp:receiver"]},
                         {"remote-key", "remote-mouse", "remote-hid"})
        self.assertEqual(groups["pnp:other-receiver"], (same_model,))
        self.assertEqual(new_groups(baseline, inventory, "bluetooth"), {"pnp:receiver": (bluetooth,)})

    def test_shared_system_container_does_not_group_unrelated_interfaces(self):
        container = "00000000-0000-0000-ffff-ffffffffffff"
        first = replace(interface("first", physical=""), container=container)
        second = replace(first, id="second")
        self.assertEqual(len(new_groups(set(), (first, second), "usb")), 2)
        self.assertEqual(group_id(first), "interface:first")

    def test_known_device_requires_transport_group_and_interface_id(self):
        device = interface("remote")
        known = RemoteIdentity("usb", group_id(device), (RemoteInterface.from_device(device),))
        self.assertTrue(known.matches(replace(device, handle=88)))
        self.assertFalse(known.matches(replace(device, id="other")))
        self.assertFalse(known.matches(replace(device, transport="bluetooth")))
        self.assertFalse(known.matches(replace(device, physical="other")))
        self.assertFalse(known.matches(replace(device, pid=0xABCD)))

    def test_upgrade_and_reload_preserve_profiles_and_both_transports(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "profiles.json"
            legacy = {
                "version": 1,
                "active": "Personalizado",
                "profiles": [{
                    "name": "Personalizado",
                    "bindings": [{"device": "remote", "kind": "key", "code": "SC:00:0001",
                                  "action": "next"}],
                }],
            }
            path.write_text(json.dumps(legacy), encoding="utf-8")
            store = ProfileStore(path)
            self.assertEqual(store.remotes, {})
            usb = RemoteIdentity("usb", "pnp:receiver", (RemoteInterface.from_device(interface("remote")),))
            wireless = interface("wireless", transport="bluetooth", physical="wireless")
            bluetooth = RemoteIdentity("bluetooth", "pnp:wireless", (RemoteInterface.from_device(wireless),))
            store.remotes = {(value.transport, value.group): value for value in (usb, bluetooth)}
            store.save()
            reloaded = ProfileStore(path)
            self.assertEqual(reloaded.remotes, store.remotes)
            self.assertEqual(reloaded.current.bindings[("remote", "key", "SC:00:0001")], "next")
