from unittest import TestCase
from unittest.mock import patch
import tempfile
import hashlib
from pathlib import Path
import subprocess
import engine
import drives
import profiles


class TestInventory(TestCase):
    def test_native(self):
        rows = engine.inventory()
        self.assertTrue(rows)
        self.assertTrue(any(d["category"]=="System" for d in rows))
        self.assertTrue(all(d["id"] and d["status"] for d in rows))
        self.assertTrue(any(d["class_guid"].startswith("{") for d in rows))

    def test_classes(self):
        for cls in ("Printer","PrintQueue","System","USB","Monitor","SoftwareComponent",
                    "Firmware","SoftwareDevice","Biometric","MTD","SecurityDevices","Unknown",
                    "SCSIAdapter","HDC","FDC","FloppyDisk"):
            row=dict(id="USB\\ABC",category=cls,name="device",status="OK")
            self.assertTrue(profiles.matches(row,profiles.CLASS_NAMES[cls.lower()],"abc",False))
        self.assertEqual(profiles.group(dict(category=None)),"Inne urządzenia")
        self.assertTrue(profiles.matches(dict(id="PCI\\1",category="",status="OK"),"","",True))
        self.assertNotEqual(profiles.group(dict(category="Printer")), profiles.group(dict(category="PrintQueue")))
        self.assertNotEqual(profiles.group(dict(category="FDC")), profiles.group(dict(category="FloppyDisk")))

    def test_errors(self):
        with self.assertRaises(ValueError):
            engine.parse_inventory("incomplete")
        with self.assertRaises(ValueError):
            drives.decode(drives.HEADER.pack(80,2,18,512,2)+bytes(512),"image")
        with self.assertRaises(ValueError):
            drives.decode(drives.HEADER.pack(0,0,18,512,2),"info")

    def test_floppy_image(self):
        for sectors in (9,18):
            header=drives.HEADER.pack(80,2,sectors,512,2)
            payload=bytes(range(256))*(80*2*sectors*2)
            with tempfile.TemporaryDirectory() as temp:
                folder=Path(temp)
                drives.write_image(header+payload,folder)
                image=next(folder.glob("*.img"))
                self.assertEqual(image.read_bytes(),payload)
                self.assertEqual(image.with_suffix(".sha256").read_text().split()[0],
                                 hashlib.sha256(payload).hexdigest())
                self.assertFalse(list(folder.glob("*.partial")))
            self.assertEqual(drives.decode(header+payload[:512],"sector")[1],payload[:512])

    def test_invalid_target(self):
        self.assertIsInstance(drives.drives(),list)
        p=subprocess.run([str(drives.EXE),"info","INVALID_TARGET","0"],capture_output=True)
        self.assertNotEqual(p.returncode,0)
        self.assertIn(b"device 1167",p.stderr)

    def test_print_queue(self):
        with patch("win32print.EnumPrinters",return_value=[dict(pPrinterName="Lab",pPortName="USB001",pDriverName="Example")]):
            result=drives.printers()
            self.assertIn("USB001",result)
            self.assertIn("Lab",result)
