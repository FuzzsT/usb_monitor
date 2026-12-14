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

    def test_short_capture_and_failed_completion(self):
        def record(ep, payload, missing=0, status=0):
            data = bytearray(27)
            struct.pack_into("<H", data, 0, 27)
            struct.pack_into("<I", data, 10, status)
            data[16] = 1
            struct.pack_into("<BBI", data, 21, ep, 3, len(payload) + missing)
            data.extend(payload)
            return struct.pack("<IIII", 1, 999999, len(data), len(data)+missing) + data

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "short.pcap"
            path.write_bytes(network.pcap_header(249) + record(129, b"abc", 5)
                             + record(1, b"ping") + record(129, b"", status=0xc0000001))
            self.assertEqual(network.verify(path), (3, 1))
            stats = network.usb_summary(path)
            self.assertEqual((stats["rx"], stats["tx"]), (3, 4))
            self.assertEqual(stats["errors"], 1)
            self.assertEqual(stats["endpoints"]["0x81"]["packets"], 2)
            self.assertEqual(network.usb_summary(path, endpoint=1)["rx"], 0)
            self.assertIn("skrócone 1", network.analyze_usb(path))

    def test_incomplete_stream_and_snaplen(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bad.pcap"
            header = network.pcap_header(249)
            record = struct.pack("<IIII", 0, 0, 27, 27) + b"\x1b" + bytes(26)
            for raw in (header + record[:-1], header + record[:15],
                        header[:16] + struct.pack("<I", 26) + header[20:] + record):
                path.write_bytes(raw)
                for reader in (network.verify, network.analyze_usb):
                    with self.assertRaises(ValueError):
                        reader(path)
