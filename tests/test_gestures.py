from tempfile import TemporaryDirectory
from pathlib import Path
import unittest

from presenter.events import Event
from presenter.gestures import MOMENTARY, GestureRouter
from presenter.profiles import ProfileStore


class GestureTests(unittest.TestCase):
    def setUp(self):
        self.seen = []
        self.effects = []
        self.router = GestureRouter(lambda action, event: self.seen.append(action), self.effects.append)
        self.actions = {"single": "spotlight", "double": "laser", "hold": "freeze"}

    def feed(self, state, stamp):
        self.router.feed(Event("remote", "key", "SC:1234", state, received=stamp), self.actions)

    def test_single_waits_for_double_window(self):
        self.feed("press", 1.0)
        self.feed("release", 1.1)
        self.router.advance(1.3)
        self.assertEqual(self.seen, [])
        self.router.advance(1.5)
        self.assertEqual(self.seen, ["spotlight"])

    def test_double_suppresses_pending_single_and_hold(self):
        self.feed("press", 1.0)
        self.feed("release", 1.1)
        self.feed("press", 1.3)
        self.router.advance(2)
        self.feed("release", 2)
        self.assertEqual(self.seen, ["laser"])

    def test_hold_suppresses_single_and_repeats(self):
        self.feed("press", 1.0)
        self.feed("repeat", 1.4)
        self.router.advance(1.7)
        self.feed("release", 1.8)
        self.assertEqual(self.seen, ["freeze"])

    def test_cancel_clears_pending_actions(self):
        self.feed("press", 1.0)
        self.feed("release", 1.1)
        self.router.clear()
        self.router.advance(2.0)
        self.assertEqual(self.seen, [])

    def test_momentary_effect_appears_on_press_and_hides_on_matching_release(self):
        actions = {MOMENTARY: "laser"}
        self.router.feed(Event("remote", "mouse", "BTN:1", "press", received=1.0), actions)
        self.assertEqual(self.effects, ["laser"])
        self.router.feed(Event("remote", "mouse", "BTN:1", "repeat", received=1.1), actions)
        self.router.feed(Event("other", "mouse", "BTN:1", "release", received=1.2), {})
        self.assertEqual(self.effects, ["laser"])
        self.router.feed(Event("remote", "mouse", "BTN:1", "release", received=1.3), actions)
        self.assertEqual(self.effects, ["laser", None])
        self.assertEqual(self.seen, [])

    def test_overlapping_presses_restore_the_effect_still_held(self):
        first = {MOMENTARY: "spotlight"}
        second = {MOMENTARY: "magnifier"}
        self.router.feed(Event("remote", "key", "1", "press", received=1.0), first)
        self.router.feed(Event("remote", "key", "2", "press", received=1.1), second)
        self.router.feed(Event("remote", "key", "2", "release", received=1.2), second)
        self.router.clear()
        self.assertEqual(self.effects, ["spotlight", "magnifier", "spotlight", None])

    def test_momentary_binding_replaces_conflicting_gestures_and_round_trips(self):
        key = ("remote", "mouse", "BTN:1")
        with TemporaryDirectory() as directory:
            path = Path(directory) / "profiles.json"
            store = ProfileStore(path)
            store.current.bind("laser", key)
            store.current.bind("freeze", key, "hold")
            store.current.bind("laser", key, MOMENTARY)
            self.assertEqual(store.current.actions_for(key), {MOMENTARY: "laser"})
            store.save()
            loaded = ProfileStore(path)
            self.assertEqual(loaded.current.actions_for(key), {MOMENTARY: "laser"})
            loaded.current.bind("spotlight", key)
            self.assertEqual(loaded.current.actions_for(key), {"single": "spotlight"})
            with self.assertRaises(ValueError):
                loaded.current.bind("next", key, MOMENTARY)

    def test_gestures_and_effect_settings_round_trip(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "profiles.json"
            store = ProfileStore(path)
            key = ("remote", "key", "SC:1234")
            for gesture, action in self.actions.items():
                store.current.bind(action, key, gesture)
            store.effects.spot_size = 560
            store.effects.laser_on_air_mouse = True
            store.save()
            loaded = ProfileStore(path)
            self.assertEqual(loaded.current.actions_for(key), self.actions)
            self.assertEqual(loaded.effects.spot_size, 560)
            self.assertTrue(loaded.effects.laser_on_air_mouse)
