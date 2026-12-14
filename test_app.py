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
            # The next GUI test runs a Tk event loop in the same thread.
            # Cancel this isolated root's pending timers before deleting their commands.
            for timer in root.tk.splitlist(root.tk.call("after", "info")):
                root.tk.call("after", "cancel", timer)  # widgets own their Tcl commands
            self.assertFalse(root.tk.call("after", "info"))
            app.quit()

    def test_formats(self):
        self.assertEqual(engine.command_bytes("41 00 ff", "HEX"), b"A\x00\xff")
        self.assertEqual(engine.command_bytes("OK", "UTF-8 + CRLF"), b"OK\r\n")
        for value in ("", "fff", "xx", "00"*1025):
            with self.assertRaises(ValueError):
                engine.command_bytes(value, "HEX")

    def test_fragmented_command(self):
        from unittest.mock import Mock
        client = Mock()
        client.recv.side_effect = [b"a", socket.timeout(), b"bc"]
        self.assertTrue(engine.expect_command(client, b"abc", threading.Event()))
        stop = threading.Event()
        stop.set()
        self.assertFalse(engine.expect_command(client, b"abc", stop))

    def test_simulator(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "demo.jsonl"
            rec = engine.Recording(path, dict(id="demo"), 9600)
            for cmd, reply in [(b"PING", b"PONG"), (b"INFO", b"v1")]:
                rec.write("tx", hex=cmd.hex())
                rec.receive(reply)
            rec.close()
            summary, preview, sizes = engine.inspect_session(path)
            self.assertIn("PONG", preview)
            self.assertEqual(sizes, {"rx": 6, "tx": 8})
            for payload in (b"PINGINFO", b"PINK"):
                clients = []
                def report(msg):
                    if "127.0.0.1:" in msg:
                        sock = socket.create_connection(("127.0.0.1", int(msg.split(":")[-1])), timeout=3)
                        clients.append(sock)
                        sock.sendall(payload)
                try:
                    if payload == b"PINK":
                        with self.assertRaisesRegex(ValueError, "Polecenie"):
                            engine.replay(path, threading.Event(), report, interactive=True)
                    else:
                        engine.replay(path, threading.Event(), report, interactive=True, speed=4)
                        with clients[0].makefile("rb") as stream:
                            self.assertEqual(stream.read(), b"PONGv1")
                finally:
                    for sock in clients:
                        sock.close()

    def test_no_rx(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "empty.jsonl"
            engine.Recording(path, dict(id="test")).close()
            with self.assertRaisesRegex(ValueError, "Brak danych RX"):
                engine.replay(path, threading.Event(), print, tcp=True)

    def test_connection_timeout_and_cancel(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "demo.jsonl"
            rec = engine.Recording(path, dict(id="demo"), 9600)
            rec.receive(b"hello")
            rec.close()
            with self.assertRaises(TimeoutError):
                engine.replay(path, threading.Event(), lambda _:None, tcp=True, connect_timeout=.05)
            stop = threading.Event()
            engine.replay(path, stop, lambda _:stop.set(), tcp=True)
            self.assertTrue(stop.is_set())

    def test_command_timeout(self):
        from unittest.mock import Mock
        client = Mock()
        with self.assertRaises(TimeoutError):
            engine.expect_command(client, b"PING", threading.Event(), timeout=0)
        client.recv.assert_not_called()
