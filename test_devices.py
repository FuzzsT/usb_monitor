from unittest import TestCase
from unittest.mock import patch, MagicMock
from types import SimpleNamespace
from pathlib import Path
import tempfile
import threading
import struct
import engine
import profiles
import network
import video


class DeviceTests(TestCase):
    def test_detect(self):
        for bus, cls, name, kind in [
            ("BTHENUM","Bluetooth","Audio","Bluetooth"),("HID","HIDClass","Input","HID"),
            ("USB","WPD","MTP USB Device","MTP"),("PCI","HDC","Standard AHCI","AHCI"),
            ("USB","SmartCardReader","Reader","SmartCardReader"),
            ("USB","Biometric","Dell ControlVault","ControlVault")]:
            result = profiles.detect(dict(id=bus+"\\demo",category=cls,name=name))
            self.assertEqual(result.split(" / ")[-1],kind)
        self.assertNotIn("AHCI",profiles.detect(dict(id="PCI\\S",category="SCSIAdapter",name="NVMe")))

    def test_counters(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder)/"rec.jsonl"
            r = engine.Recording(p,dict(id="dev"),115200)
            r.transmit(b"PING")
            r.receive(b"PONG\n")
            self.assertEqual((r.sent,r.total),(4,5))
            r.close()
            self.assertEqual(engine.inspect_session(p)[2],dict(tx=4,rx=5))
            other = p.with_name("events.jsonl")
            engine.Recording(other,dict(id="dev")).close()
            self.assertNotIn("RX 0",engine.inspect_session(other)[0])

    def test_transfer_counts(self):
        raw = network.pcap_header(249)
        for endpoint,payload in [(0x81,b"abc"),(1,b"ping"),(0x82,b"")]:
            pkt = bytearray(27)
            struct.pack_into("<H",pkt,0,27)
            struct.pack_into("<BBI",pkt,21,endpoint,3,len(payload))
            pkt.extend(payload)
            raw += struct.pack("<IIII",1,2,len(pkt),len(pkt))+pkt
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"usb.pcap"
            path.write_bytes(raw)
            self.assertIn("RX 3 B • TX 4 B",network.analyze_usb(path))

    def test_continuous_camera(self):
        # Exercise the OBS streaming logic independently of the optional wheel.
        # The real x64 module is imported by the packaged x64 smoke test.
        camera = MagicMock()
        backend = SimpleNamespace(Camera=camera)
        with tempfile.TemporaryDirectory() as folder, patch.dict("sys.modules", {"pyvirtualcam":backend}):
            messages = []
            video.camera_session("--test", Path(folder)/"cam.avi",threading.Event(),
                                 lambda *args:None,True,False,messages.append)
            camera.assert_called_once()
            output = camera.return_value.__enter__.return_value
            self.assertGreater(output.send.call_count,1)
            self.assertTrue(any("REPLAY" in m for m in messages))

    def test_ui_send_receive(self):
        from unittest.mock import Mock
        import monitor
        with tempfile.TemporaryDirectory() as folder, patch("monitor.messagebox.askyesno",return_value=True):
            ui = monitor.App.__new__(monitor.App)
            ui.state = Mock()
            ui.note = Mock()
            ui.command = Mock()
            ui.format = Mock()
            ui.command.get.return_value = "PING"
            ui.format.get.return_value = "UTF-8"
            ui.port = Mock(port="COM10",in_waiting=2)
            ui.port.read.return_value = b"OK"
            ui.port.write.return_value = 4
            ui.rec = engine.Recording(Path(folder)/"rec.jsonl",dict(id="test"),115200)
            ui.send()
            ui.rec.close()
            self.assertIn("RX 2 B • TX 4 B", ui.state.set.call_args.args[0])
