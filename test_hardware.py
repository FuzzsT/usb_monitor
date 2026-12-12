from unittest import TestCase
from unittest.mock import patch
from pathlib import Path
import tempfile
import struct
import engine
import screens
import network


class HardwareTests(TestCase):
    def test_serial(self):
        parent = r"USB\VID_AAAA&PID_BBBB\7&1234"
        child = r"USB\VID_AAAA&PID_BBBB&MI_00\4&9876"
        devices = {parent:dict(id=parent,driver_key="root",parent="hub"),
                   child:dict(id=child,driver_key="child",parent=parent)}
        engine.assign_serials(devices,"root\tVID_AAAA&PID_BBBB\tTEST001")
        self.assertEqual(devices[child]["serial"],"TEST001")
        engine.assign_serials(devices,"root\tVID_0000&PID_BBBB\twrong")
        self.assertFalse(devices[child]["serial"])

    def test_positions(self):
        saved = dict(a=dict(primary=True,x=0,y=0,w=100,h=100,name="1"),
                     b=dict(primary=False,x=100,y=0,w=100,h=100,name="2"))
        current = dict(b=dict(saved["b"],name="1"),a=dict(saved["a"],name="2"))
        self.assertEqual(screens.plan(current,saved)[0][0],"2")
        with self.assertRaises(ValueError):
            screens.plan(dict(a=current["a"]),saved)
        import win32api
        self.assertTrue(hasattr(win32api,"ChangeDisplaySettingsEx"))
        self.assertTrue(hasattr(win32api.EnumDisplaySettings(None,-1),"Position_x"))

    def test_capture(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)/"test.pcap"
            block = struct.pack("<IIII",1,500,27,27)
            data = bytes(19)+b"\x07"+bytes(7)
            network.usbpacket(block,data,7)
            with self.assertRaises(ValueError):
                network.usbpacket(block,data,6)
            for link in (1,249):
                p.write_bytes(network.pcap_header(link)+block+data)
                self.assertEqual(network.verify(p),(1,0))
                p.write_bytes(p.read_bytes()[:-1])
                with self.assertRaises(ValueError):
                    network.verify(p)

    def test_usb_list(self):
        with patch("network.usbtool",return_value="test"),patch("network.subprocess.run") as run:
            run.return_value.stdout = b"interface {value=\\\\.\\USBPcap1}\nvalue {arg=99}{value=3}{display=[3] serial}{enabled=true}"
            self.assertEqual(network.usbchoices(),[(r"\\.\USBPcap1",3,"[3] serial")])

    def test_wrong_interface(self):
        a = dict(guid="abc",id="usb1",name="WiFi",media=9)
        with patch("network.adapters",return_value=[dict(a,guid="def")]),patch("network.subprocess.run") as call:
            with self.assertRaises(RuntimeError):
                network.connect(a,"lab","lab")
            call.assert_not_called()

    def test_uart(self):
        self.assertEqual(engine.parse_uart("9600 7E2"),dict(baudrate=9600,bytesize=7,parity="E",stopbits=2))
        self.assertFalse(engine.compatible(dict(id="same",port="COM1"),dict(id="same",port="LPT1")))
        self.assertFalse(engine.compatible(dict(serial="abc"),dict(serial="xyz")))
        with patch("engine.virtual_ports",return_value=["COM19"]):
            with self.assertRaises(ValueError):
                engine.VirtualClient("COM3",None)

    def test_ping_pong(self):
        from threading import Event
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)/"test.jsonl"
            r = engine.Recording(p, dict(id="u",uart="9600 7E2"),9600)
            r.write("tx",hex=b"PING".hex())
            r.receive(b"PONG")
            r.close()
            with patch("engine.virtual_ports",return_value=["COM19"]),patch("serial.Serial") as serial:
                serial.return_value.read.return_value=b"PING"
                serial.return_value.write.return_value=4
                engine.replay(p,Event(),lambda msg:None,com="COM19")
                serial.return_value.write.assert_called_once_with(b"PONG")
                serial.return_value.close.assert_called_once()
