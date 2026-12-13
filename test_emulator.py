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

    def test_application(self):
        from usb_emulator import target_for
        with TemporaryDirectory() as folder:
            video = Path(folder) / "camera.avi"
            self.assertEqual(target_for(video), "obs64.exe")
            side = video.with_suffix(".avi.target.json")
            side.write_text('{"target":"example.exe"}')
            self.assertEqual(target_for(video), "example.exe")
            side.write_text('{"target":"../example.exe"}')
            with self.assertRaises(ValueError):
                target_for(video)
            self.assertEqual(target_for(Path(folder) / "other.jsonl"), "")

    def test_app_cycle(self):
        from usb_emulator import supervise
        from threading import Event
        from unittest.mock import patch
        stop = Event()
        log = []
        def report(msg):
            log.append(msg)
            if log.count("Czekam na example.exe") == 2:
                stop.set()
        with patch("usb_emulator.running", side_effect=[True, True, False, False, True]):
            supervise(Profile(target="example.exe", delay=0), stop, report)
        self.assertEqual(sum(m.startswith("Start") for m in log), 1)
        self.assertEqual(log.count("Czekam na example.exe"), 2)

    def test_interactive_loopback(self):
        import json
        import socket
        import threading
        import engine
        with TemporaryDirectory() as folder:
            path = Path(folder) / "recording.jsonl"
            events = [{"event":"start","device":{"id":"TEST"},"ms":0},
                      {"event":"tx","hex":"50494e47","ms":0},
                      {"event":"rx","hex":"504f4e47","ms":1},
                      {"event":"stop","ms":2}]
            path.write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf8")
            stop = threading.Event()
            peers = []
            def report(msg):
                if msg.startswith("Połącz klienta TCP"):
                    port = int(msg.rsplit(":", 1)[1])
                    sock = socket.create_connection(("127.0.0.1", port), timeout=3)
                    peers.append(sock)
                    self.addCleanup(sock.close)
                    sock.sendall(b"PING")
            engine.replay(path, stop, report, interactive=True)
            self.assertEqual(peers[0].makefile("rb").read(), b"PONG")

    def test_target_rejects_windows_paths(self):
        for name in (r"C:\\test.exe", r"..\\test.exe", "test.exe:stream.exe", "test.exe\n"):
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    Profile(target=name).validate()

    def test_recording_summary(self):
        from usb_emulator import recording_summary
        import json
        with TemporaryDirectory() as folder:
            path = Path(folder) / "sample.jsonl"
            events = [{"event":"start","device":{"id":"LAB"},"ms":0}, {"event":"rx","hex":"0102","ms":10}, {"event":"stop","ms":20}]
            path.write_text("".join(json.dumps(e)+"\\n" for e in events), encoding="utf8")
            self.assertIn("RX 2 B", recording_summary(path))

    def test_recording_integrity(self):
        from usb_emulator import file_digest, verify_recording
        with TemporaryDirectory() as folder:
            path = Path(folder) / "recording.avi"
            path.write_bytes(b"abc")
            digest = file_digest(path)
            self.assertEqual(digest, "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")
            verify_recording(path, digest)
            path.write_bytes(b"changed")
            with self.assertRaises(ValueError):
                verify_recording(path, digest)
