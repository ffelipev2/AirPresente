import json
from pathlib import Path
import tempfile
import unittest

from presenter.profiles import BASE_PROFILES, Profile, ProfileStore


class ProfileTests(unittest.TestCase):
    def test_reassigning_a_button_removes_the_previous_function(self):
        profile = Profile("Personalizado")
        key = ("interface", "key", "SC:00:0001")
        profile.bind("previous", key)
        profile.bind("next", key)
        self.assertEqual(profile.bindings, {key: "next"})

    def test_relearning_keeps_other_transport_bindings(self):
        profile = Profile("Perfil")
        old_usb = ("usb", "key", "SC:00:0001")
        new_usb = ("usb", "key", "SC:00:0002")
        bt = ("bluetooth", "hid", "R01:000C:00E9")
        profile.bind("next", old_usb)
        profile.bind("next", bt)
        profile.bind("next", new_usb)
        self.assertEqual(profile.bindings, {bt: "next", new_usb: "next"})

    def test_default_profiles_and_persistence(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "settings" / "profiles.json"
            store = ProfileStore(path)
            self.assertEqual(tuple(store.profiles), BASE_PROFILES)
            store.active = "Docencia y programación"
            signature = ("interface", "mouse", "BTN:2")
            store.current.bind("primary", signature)
            store.save()
            reloaded = ProfileStore(path)
            self.assertEqual(reloaded.active, store.active)
            self.assertEqual(reloaded.current.bindings[signature], "primary")
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["version"], 1)

    def test_unreadable_settings_are_preserved(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "profiles.json"
            path.write_text("archivo original", encoding="utf-8")
            store = ProfileStore(path)
            self.assertTrue(store.error)
            with self.assertRaises(OSError):
                store.save()
            self.assertEqual(path.read_text(encoding="utf-8"), "archivo original")

    def test_non_button_and_unknown_actions_are_rejected(self):
        profile = Profile("Perfil")
        with self.assertRaises(ValueError):
            profile.bind("unknown", ("remote", "key", "SC:00:0001"))
        with self.assertRaises(ValueError):
            profile.bind("next", ("remote", "report", "R00"))
        self.assertEqual(profile.bindings, {})
