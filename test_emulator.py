import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from usb_emulator import Profile, source_info, Session


class Tests(unittest.TestCase):
    def test_profile(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'profile.json'
            p = Profile.load(path)
            self.assertTrue(p.serial.startswith('LAB-'))
            self.assertEqual(p, Profile.load(path))
            p.serial = 'LAB-001'
            p.save(path)
            self.assertEqual(p, Profile.load(path))
            p.serial = ''
            with self.assertRaises(ValueError):
                p.save(path)
            self.assertEqual(Profile.load(path).serial, 'LAB-001')

    def test_sources(self):
        self.assertEqual(source_info({'id': r'USB\VID_0001&PID_0002\009', 'serial': ''})[1], '009 (ID)')
        self.assertEqual(source_info({'device': {'serial': '0012'}})[1], '0012')
        self.assertEqual(source_info({'id': r'USB\VID_0001&PID_0002\4&55&0&1'})[1], '—')

    def test_session(self):
        s = Session('LAB-001')
        self.assertEqual(s.request('SN'), 'LAB-001')
        self.assertEqual(s.request('PING'), 'PONG')
        self.assertEqual((s.tx, s.rx), (2, 2))
        with self.assertRaises(ValueError):
            s.request('INVALID')
        self.assertEqual(s.tx, 2)
