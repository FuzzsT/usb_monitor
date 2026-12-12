from unittest import TestCase
from unittest.mock import patch
import tempfile
from pathlib import Path
import threading
import flux


class FluxTests(TestCase):
    def test_roundtrip(self):
        flux.selftest()

    def test_wrong_device(self):
        with patch("flux.ports",return_value={"COM9":("other",)}),patch("flux.launch") as run:
            with self.assertRaises(ValueError):
                flux.capture(None,"COM9",("target",),"A",next(iter(flux.PROFILES)),3,threading.Event())
            run.assert_not_called()

    def test_corrupt(self):
        with tempfile.TemporaryDirectory() as name:
            path=Path(name)/"bad.scp"
            path.write_bytes(b"SCP\0\0\1"+bytes(681)+b"x")
            with self.assertRaisesRegex(ValueError,"suma"):
                flux.check_scp(path)

    def test_scope(self):
        with patch("flux.ports",return_value={"COM9":("target",)}),patch("flux.launch") as run:
            with self.assertRaises(ValueError):
                flux.capture(None,"COM9",("target",),"Z",next(iter(flux.PROFILES)),3,threading.Event())
            run.assert_not_called()
