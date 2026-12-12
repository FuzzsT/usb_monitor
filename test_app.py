from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import threading
import socket
import engine


class TestMonitor(unittest.TestCase):
    def test_diff(self):
        a = dict(id="a", arrival="1")
        b = dict(id="b", arrival="2")
        before = {"a": a}
        self.assertEqual(list(engine.changes(before, before)), [])
        self.assertEqual(list(engine.changes(before, {"b": b})), [("disconnect", a), ("connect", b)])
        self.assertEqual(next(engine.changes(before, {"a": dict(a, arrival="2")}))[0], "reconnect")
        self.assertEqual(next(engine.changes(before, {"a": dict(a, status="Error")}))[0], "change")

    def test_oem_only(self):
        for inf in ("usb.inf", "../oem1.inf", "oem1.inf /delete", None):
            with self.assertRaises(ValueError):
                engine.backup(dict(inf=inf), None)

    def test_roundtrip(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "session.jsonl"
            out = path.with_suffix(".bin")
            rec = engine.Recording(path, dict(id="fake", name="demo"), 9600)
            rec.write("disconnect")
            rec.write("connect")
            rec.receive(bytes(range(256)))
            rec.receive(b"end")
            rec.close()
            engine.export_rx(path, out)
            self.assertEqual(out.read_bytes(), bytes(range(256))+b"end")
            self.assertEqual(list(engine.rows(path))[-1]["size"], 259)
            clients = []
            def report(msg):
                if "127.0.0.1:" in msg:
                    clients.append(socket.create_connection(("127.0.0.1", int(msg.split(":")[-1])), timeout=3))
            engine.replay(path, threading.Event(), report, True)
            with clients[0] as client, client.makefile("rb") as stream:
                self.assertEqual(stream.read(), out.read_bytes())

    def test_ui(self):
        import monitor
        from unittest.mock import patch
        root = monitor.tk.Tk()
        with patch.object(monitor.App, "poll", return_value=None):
            app = monitor.App(root)
            device = dict(id="USB\\VID_0001\\demo", name="Demo", category="Ports", port="COM3",
                          status="OK", arrival="2026-01-01T10:10:10.0000000Z", inf="usb.inf", version="1")
            app.update({device["id"]: device})
            self.assertEqual(app.selected(), device)
            app.update({})
            self.assertIsNone(app.selected())
            app.quit()
