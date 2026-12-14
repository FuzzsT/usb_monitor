import socket
import threading
import unittest
import artnet


class ArtNetTests(unittest.TestCase):
    def test_local_handshake(self):
        self.assertIn("PASS", artnet.selftest())

    def test_decode_dmx(self):
        kind, info = artnet.decode(artnet._test_dmx(32767, b"\x01\x02"))
        self.assertEqual(kind, "dmx")
        self.assertEqual(info["universe"], 32767)
        self.assertEqual(info["levels"], b"\x01\x02")
        for payload in (b"", b"invalid", artnet._test_dmx(0, b"x"),
                        artnet._test_dmx(32768), artnet._test_dmx()[:-1],
                        artnet._test_reply()[:100]):
            with self.assertRaises(ValueError):
                artnet.decode(payload)

    def test_invalid_ip(self):
        for host in ("invalid", "224.1.1.1", "255.255.255.255"):
            with self.assertRaises(ValueError):
                artnet.open_receiver(host)

    def test_receiver_start_stream_stop(self):
        stop, ready, received = threading.Event(), threading.Event(), threading.Event()
        samples, errors = [], []
        def report(item):
            samples.append(item)
            ready.set()
            if item["dmx"]:
                received.set()
        def run():
            try:
                artnet.receive("127.0.0.1", stop, report, port=0)
            except Exception as error:
                errors.append(error)
                ready.set()
        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        try:
            self.assertTrue(ready.wait(3))
            self.assertFalse(errors)
            self.assertEqual(samples[0]["status"], "WAITING")
            endpoint = samples[0]["endpoint"]
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
                sender.sendto(artnet._test_poll(), endpoint)
                sender.sendto(artnet._test_dmx(9, b"\x12\x34"), endpoint)
                self.assertTrue(received.wait(3))
            self.assertEqual(samples[-1]["status"], "STREAMING")
            self.assertEqual(samples[-1]["universe"], 9)
        finally:
            stop.set()
            thread.join(3)
        self.assertFalse(thread.is_alive())
        self.assertFalse(errors)
        with artnet.open_receiver(*endpoint):
            pass

    def test_unicast_probe(self):
        with artnet.open_receiver("127.0.0.1", 0) as node:
            node.settimeout(3)
            errors = []
            def reply():
                try:
                    data, peer = node.recvfrom(2048)
                    self.assertEqual(artnet.decode(data)[0], "poll")
                    node.sendto(artnet._test_reply(), peer)
                except Exception as error:
                    errors.append(error)
            thread = threading.Thread(target=reply, daemon=True)
            thread.start()
            try:
                result = artnet.probe_node("127.0.0.1", "127.0.0.1",
                                           port=node.getsockname()[1], source_port=0)
                self.assertIn("PASS", result)
            finally:
                thread.join(4)
            self.assertFalse(errors)
            self.assertFalse(thread.is_alive())


class StreamTests(unittest.TestCase):
    def test_partial_loss_and_source_identity(self):
        streams = artnet.Streams()
        a, b = ("127.0.0.1", 6454), ("127.0.0.2", 6454)
        self.assertEqual(streams.snapshot(1, 3)["active"], 0)
        streams.observe(a, 9, 512, 1)
        streams.observe(b, 9, 16, 3)
        streams.observe(b, 10, 64, 4)
        self.assertEqual(streams.snapshot(4, 3)["active"], 3)
        result = streams.snapshot(4.01, 3)
        self.assertEqual((result["active"], result["stale"]), (2, 1))
        self.assertEqual(result["silent"], [("127.0.0.1", 9)])
        self.assertEqual(result["dmx_peer"], b)
        streams.observe(a, 9, 128, 5)
        self.assertEqual(streams.snapshot(5, 3)["stale"], 0)
        self.assertEqual(streams.snapshot(9, 3)["active"], 0)

    def test_bounded_history(self):
        streams = artnet.Streams(limit=2)
        for u in (1, 2, 1, 3):
            streams.observe(("127.0.0.1", 6454), u, 2, 1)
        result = streams.snapshot(5, 3)
        self.assertEqual(result["evicted"], 1)
        self.assertEqual([u for _, u in result["silent"]], [1, 3])

    def test_poll_does_not_replace_dmx_source(self):
        from unittest.mock import patch, MagicMock
        stop = threading.Event()
        frames = [(artnet._test_dmx(3), ("127.0.0.1", 6454)),
                  (artnet._test_poll(), ("127.0.0.2", 6454))]
        def read(_):
            packet = frames.pop(0)
            if not frames:
                stop.set()
            return packet
        sock = MagicMock()
        sock.recvfrom.side_effect = read
        samples = []
        with patch.object(artnet, "open_receiver") as receiver:
            receiver.return_value.__enter__.return_value = sock
            artnet.receive("127.0.0.1", stop, samples.append)
        self.assertEqual(samples[-1]["peer"][0], "127.0.0.2")
        self.assertEqual(samples[-1]["dmx_peer"][0], "127.0.0.1")
        self.assertEqual(samples[-1]["status"], "STREAMING")

    def test_partial_status_then_recovery(self):
        from unittest.mock import patch, MagicMock
        stop = threading.Event()
        frames = iter([(1, 0), (2, 1), (2, 4), (1, 5)])
        samples = []
        sock = MagicMock()
        with patch.object(artnet, "time") as clock, patch.object(artnet, "open_receiver") as receiver:
            clock.monotonic.return_value = 0
            receiver.return_value.__enter__.return_value = sock
            def read(_):
                universe, now = next(frames)
                clock.monotonic.return_value = now
                if now == 5:
                    stop.set()
                return artnet._test_dmx(universe), ("127.0.0.1", 6454)
            sock.recvfrom.side_effect = read
            artnet.receive("127.0.0.1", stop, samples.append)
        self.assertIn("PARTIAL", [s["status"] for s in samples])
        self.assertEqual(samples[-1]["status"], "STREAMING")
        self.assertEqual(samples[-1]["active"], 2)
        self.assertEqual(len(samples[-1]["rows"]), 2)


    def test_details_preserve_counts_and_snapshot(self):
        streams = artnet.Streams(limit=2)
        peer = ("127.0.0.1", 6454)
        streams.observe(peer, 1, 16, 0)
        streams.observe(peer, 1, 32, 1)
        streams.observe(peer, 2, 64, 4)
        rows = streams.details(4.01, 3)
        self.assertEqual(rows[0], ("127.0.0.1", 1, "STALE", 2, 32, 3010))
        self.assertEqual(rows[1][2], "ACTIVE")
        streams.observe(peer, 3, 32, 5)
        self.assertEqual([r[1] for r in streams.details(5, 3)], [2, 3])
        self.assertEqual(rows[0][1], 1)

    def test_stream_csv_and_no_overwrite(self):
        from pathlib import Path
        import csv
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "report.csv"
            rows = [("127.0.0.1", 17, "STALE", 23, 512, 3100)]
            artnet.export_streams(target, rows)
            with self.assertRaises(FileExistsError):
                artnet.export_streams(target, [])
            with target.open(encoding="utf-8-sig", newline="") as stream:
                self.assertEqual(list(csv.reader(stream, delimiter=";"))[1], list(map(str, rows[0])))

    def test_stream_table_filter(self):
        import tkinter as tk
        import artnet_ui
        root = tk.Tk()
        self.addCleanup(root.destroy)
        root.withdraw()
        rows = [("127.0.0.1", u, "STALE", 1, 2, 4000) for u in range(7)]
        rows.append(("127.0.0.2", 7, "ACTIVE", 4, 8, 10))
        table = artnet_ui.stream_window(root, rows, 0)
        self.assertEqual(len(table.get_children()), 8)
        table.master.nametowidget("bar.only_stale").invoke()
        self.assertEqual(len(table.get_children()), 7)
        table.replace_snapshot([rows[0], rows[-1]], 0)
        self.assertEqual(len(table.get_children()), 1)
        table.master.nametowidget("bar.only_stale").invoke()
        self.assertEqual(len(table.get_children()), 2)
