from unittest import TestCase
from unittest.mock import patch, Mock
import threading
import autocom
import diagnostics
import identity
import network


class Connections(TestCase):
    def test_composite_mac(self):
        hub = r"USB\ROOT_HUB30\0"
        parent = r"USB\VID_AAAA&PID_BBBB\1"
        nic = r"USB\VID_AAAA&PID_BBBB&MI_02\2"
        rows={hub:dict(id=hub,category="USB"),parent:dict(id=parent,parent=hub),
              nic:dict(id=nic,parent=parent,category="Net")}
        a=dict(id=nic.lower(),guid="a",mac="02-00-AB-CD-EF-01",permanent="0123456789ab")
        identity.describe(rows,[a])
        self.assertEqual(rows[parent]["mac"],"02:00:AB:CD:EF:01")
        self.assertEqual(rows[nic]["permanent_mac"],"01:23:45:67:89:AB")
        self.assertFalse(rows[hub]["mac"])
        self.assertIn("Hub USB",rows[hub]["connection"])
        identity.describe(rows,[a,dict(a,guid="b")])
        self.assertFalse(rows[nic]["mac"])
        self.assertFalse(identity.mac("00-00-00-00-00-00"))

    def test_optical_and_virtual(self):
        rows={r"USB\123":dict(id=r"USB\123",name="Digi AnywhereUSB",service="awusb"),
              "disc":dict(id="disc",parent=r"USB\123",category="CDROM"),
              "card":dict(id="card",name="USB Multi-Card Reader",category="DiskDrive"),
              "other":dict(id="other",category="CDROM"),
              "soft":dict(id=r"SWD\XYZ")}
        identity.describe(rows,[])
        self.assertIn("USB CD/DVD",rows["disc"]["connection"])
        self.assertTrue(rows["disc"]["via_digi"])
        self.assertFalse(rows["other"]["via_usb"])
        self.assertTrue(rows["soft"]["virtual_hint"])
        self.assertIn("kart pamięci",rows["card"]["connection"])

    def test_fido_marker(self):
        self.assertTrue(identity.fido(dict(id=r"HID\abc",hardware_ids=r"HID_DEVICE_UP:F1D0_U:0001")))
        self.assertFalse(identity.fido(dict(id=r"SWD\abc",name="FIDO2")))
        with patch("diagnostics.hello",return_value="test"),patch("diagnostics.service",return_value="OK"):
            self.assertIn("Brak rozpoznanej",diagnostics.report({},None))

    def test_port_score(self):
        for codec in ("ascii","utf-8","utf-16-le","utf-16-be","cp1250"):
            sample = "temperature=26.3;\r\n" if codec!="cp1250" and codec!="utf-8" else "temperature=26.3; próba\r\n"
            score,kind=autocom.classify(sample.encode(codec))
            self.assertEqual(kind,codec)
            self.assertGreaterEqual(score,75)
        for data in (b"",bytes(512),bytes(range(256))):
            self.assertLess(autocom.classify(data)[0],75)

    def test_auto_receive_only(self):
        with patch("autocom.serial.Serial") as serial,patch("autocom.sample") as get:
            get.side_effect=lambda p,m,s: b"temperature=21.7\r\n" if m=="19200 8N1" else bytes(16)
            ranked=autocom.probe("COM3",threading.Event(),lambda _:None)
            self.assertEqual(ranked[0][1],"19200 8N1")
            serial.return_value.write.assert_not_called()
            serial.return_value.close.assert_called_once()

    def test_late_com(self):
        import monitor
        ui=monitor.App.__new__(monitor.App)
        ui.root=Mock()
        ui.rec=Mock()
        ui.rec.key="USB1"
        ui.rec.device=dict(id="USB1",port="COM8",uart="9600 8N1",serial="ABC")
        ui.state=Mock()
        ui.note=Mock()
        ui.port=ui.retry_job=None
        d=dict(id="USB1",port="",status="CM 28",name="Lab")
        ui.devices={"USB1":d}
        with patch("serial.Serial") as port:
            ui.open_port(d)
            port.assert_not_called()
            d.update(port="COM8",status="OK",serial="ABC")
            ui.root.after.call_args.args[1]()
            port.assert_called_once()
            self.assertIsNone(ui.retry_job)
            self.assertIsNone(identity.retry_delay(6))

    def test_no_retry_different_serial(self):
        import monitor
        ui=monitor.App.__new__(monitor.App)
        ui.root=Mock()
        ui.rec=Mock()
        ui.rec.device=dict(id="same",port="COM1",serial="abc",uart="115200 8N1")
        ui.state=Mock()
        ui.note=Mock()
        ui.port=ui.retry_job=None
        with patch("serial.Serial") as port:
            ui.open_port(dict(id="same",port="COM1",serial="xyz",status="OK",name="test"))
            port.assert_not_called()
            ui.root.after.assert_not_called()

    def test_slow_descriptor_does_not_block_scan(self):
        import engine
        key=r"USB\VID_AAAA&PID_BBBB\1"
        device={key:dict(id=key,driver_key="root",parent="hub")}
        lookup=engine.SerialLookup()
        with patch("engine.threading.Thread") as thread,patch("engine.read_serials",return_value="root\tVID_AAAA&PID_BBBB\tS123"):
            lookup.fill(device)
            self.assertEqual(device[key]["serial"],"")
            args=thread.call_args.kwargs["args"]
            lookup.complete(*args)
            lookup.fill(device)
            self.assertEqual(device[key]["serial"],"S123")
            lookup.fill({})
            lookup.complete(*args)
            self.assertFalse(lookup.cache)

    def test_tag_filters(self):
        d=dict(virtual_hint=True,connection="USB CD/DVD • AnywhereUSB",mac="",via_usb=True)
        for t in ("USB","USB CD/DVD","Wirtualne","AnywhereUSB"):
            self.assertTrue(identity.has_tag(d,t))
        self.assertFalse(identity.has_tag(d,"Z adresem MAC"))
