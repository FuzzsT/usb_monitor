import struct
import tempfile
import unittest
from pathlib import Path
from verify_pe import machine, verify


class PETests(unittest.TestCase):
    def test_architecture_check(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / "demo.exe"
            header = bytearray(80)
            header[:2] = b"MZ"
            struct.pack_into("<I", header, 60, 64)
            header[64:68] = b"PE\0\0"
            struct.pack_into("<H", header, 68, 0x014c)
            p.write_bytes(header)
            self.assertEqual(machine(p), 0x014c)
            verify("x86", [p])
            with self.assertRaises(RuntimeError):
                verify("x64", [p])
