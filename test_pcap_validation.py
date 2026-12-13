import struct
import tempfile
import unittest
from pathlib import Path
import network


class PcapValidationTests(unittest.TestCase):
    def test_invalid_record_metadata(self):
        for usec, original in [(1000000, 27), (0, 26)]:
            with self.subTest(usec=usec, original=original):
                packet = bytearray(27)
                struct.pack_into("<H", packet, 0, 27)
                with tempfile.TemporaryDirectory() as folder:
                    path = Path(folder) / "synthetic.pcap"
                    path.write_bytes(network.pcap_header(249) +
                                     struct.pack("<IIII", 1, usec, 27, original) + packet)
                    with self.assertRaises(ValueError):
                        network.verify(path)
                    with self.assertRaises(ValueError):
                        network.analyze_usb(path)
