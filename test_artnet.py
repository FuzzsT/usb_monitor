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
