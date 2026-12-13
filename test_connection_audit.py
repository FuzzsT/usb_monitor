import json
import struct
import tempfile
import unittest
import zipfile
from pathlib import Path
from connection_audit import audit, format_report


class ArchiveAuditTests(unittest.TestCase):
    def test_pnp_not_data(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.zip"
            d = {"name":"USB Test", "category":"USBDevice", "service":"WINUSB", "status":"OK", "serial":"private"}
            with zipfile.ZipFile(path, "w") as z:
                z.writestr("20260101.json", json.dumps(d))
                z.writestr("sessions/a.jsonl", json.dumps({"event":"start","device":d,"baud":None}) + "\n" + json.dumps({"event":"stop"}))
                z.writestr("captures/a.json", json.dumps({"packets":200,"rx":10,"tx":20,"truncated":0}))
                z.writestr("captures/a.pcap", struct.pack("<IHHIIII",0xa1b2c3d4,2,4,0,0,65535,249))
                z.writestr("../never_extract", "ignored")
            info = audit(path)
            self.assertEqual(info["sessions"]["pnp"], 1)
            self.assertEqual(info["sessions"]["data"], 0)
            self.assertEqual(info["captures"]["usb"], 1)
            self.assertEqual(info["totals"]["packets"], 200)
            result = format_report(info)
            self.assertIn("WINUSB", result)
            self.assertNotIn("private", result)
            self.assertIn("Brak danych sesji", result)
            self.assertIn("nie są dowodem wyjścia Art-Net", result)

    def test_rx_and_corrupt_session(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.zip"
            with zipfile.ZipFile(path,"w") as z:
                z.writestr("sessions/one.jsonl",'{"event":"start","baud":9600}\n{"event":"rx","hex":"aabb"}')
                z.writestr("sessions/two.jsonl",'{"event":"start","baud":None}\nnot json')
            info = audit(path)
            self.assertEqual(info["sessions"]["data"], 1)
            self.assertEqual(info["sessions"]["invalid"], 1)

    def test_compare_endpoint_reports(self):
        from connection_audit import compare_endpoints
        with tempfile.TemporaryDirectory() as folder:
            a, b = Path(folder) / "a.json", Path(folder) / "b.json"
            a.write_text(json.dumps({"rows":[]}))
            b.write_text(json.dumps({"rows":[{"protocol":"UDP","local":"0.0.0.0:6454",
                          "process":"test.exe","state":"BOUND"}, {"protocol":"TCP","local":"0.0.0.0:6454","process":"other.exe"}]}))
            result = compare_endpoints(a,b)
            self.assertIn("pojawiło się gniazdo", result)
            self.assertIn("test.exe", result)
            self.assertNotIn("other.exe", result)
            self.assertIn("nie przesyłanie ArtDMX", result)
