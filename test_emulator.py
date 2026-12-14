import unittest
import emulator


class EmulatorTests(unittest.TestCase):
    def test_synthetic_session_and_artnet(self):
        self.assertIn("PASS", emulator.selftest())
