import unittest

from presenter.events import EventDecoder


class DecoderTests(unittest.TestCase):
    def setUp(self):
        self.decoder = EventDecoder("interface")

    def test_keyboard_repetition_and_release(self):
        press = self.decoder.keyboard(0x4B, 2, 0x25)
        repeated = self.decoder.keyboard(0x4B, 2, 0x25)
        release = self.decoder.keyboard(0x4B, 3, 0x25)
        self.assertEqual((press.state, repeated.state, release.state), ("press", "repeat", "release"))
        self.assertEqual(press.signature, release.signature)
        self.assertTrue(press.can_learn)
        self.assertFalse(repeated.can_learn)
        self.assertIsNone(self.decoder.keyboard(0xFF, 0, 0xFF))

    def test_mouse_edges_and_wheel(self):
        events = list(self.decoder.mouse(0x0403, -120, 1, 2, 0))
        self.assertEqual([(event.kind, event.state) for event in events],
                         [("mouse", "press"), ("mouse", "release"),
                          ("wheel", "change"), ("motion", "change")])
        self.assertEqual(events[2].detail, "-120")

    def test_hid_report_id_states_do_not_interfere(self):
        activated = list(self.decoder.hid(b"\x01\x01", {(0x0C, 0xE9)}))
        other = list(self.decoder.hid(b"\x02\x00", set()))
        same = list(self.decoder.hid(b"\x01\x01", {(0x0C, 0xE9)}))
        released = list(self.decoder.hid(b"\x01\x00", set()))
        self.assertEqual(activated[0].code, "R01:000C:00E9")
        self.assertEqual(activated[0].state, "press")
        self.assertEqual(other, [])
        self.assertEqual(same, [])
        self.assertEqual(released[0].state, "release")

    def test_opaque_report_cannot_be_learned(self):
        first = list(self.decoder.hid(b"\x04\xA7", None))
        repeated = list(self.decoder.hid(b"\x04\xA7", None))
        self.assertFalse(first[0].can_learn)
        self.assertEqual(first[0].detail, "04 A7")
        self.assertEqual(repeated, [])
