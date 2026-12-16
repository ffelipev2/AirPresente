import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from presenter.profiles import Preferences, ProfileStore


class PreferenceTests(unittest.TestCase):
    def test_existing_profiles_load_with_default_preferences(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "profiles.json"
            path.write_text(json.dumps({
                "version": 1, "active": "Personalizado",
                "profiles": [{"name": "Personalizado", "bindings": [
                    {"device": "control", "kind": "key", "code": "SC:1", "action": "laser"},
                ]}],
            }), encoding="utf-8")
            store = ProfileStore(path)
            self.assertEqual(store.preferences, Preferences())
            self.assertEqual(store.current.bindings[("control", "key", "SC:1")], "laser")

    def test_preferences_and_bindings_are_saved_together(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "profiles.json"
            store = ProfileStore(path)
            store.current.bind("magnifier", ("control", "key", "SC:2"), "momentary")
            store.preferences = Preferences(actions_enabled=True, direct_hid=True, preview_mode="magnifier")
            store.effects.lens_size = 310
            store.save()
            reopened = ProfileStore(path)
            self.assertEqual(reopened.preferences, store.preferences)
            self.assertEqual(reopened.current.actions_for(("control", "key", "SC:2")), {"momentary": "magnifier"})
            self.assertEqual(reopened.effects.lens_size, 310)

    def test_invalid_preferences_do_not_enable_input(self):
        preferences = Preferences.from_json({"actions_enabled": "true", "direct_hid": 1, "preview_mode": "invalid"})
        self.assertEqual(preferences, Preferences())
