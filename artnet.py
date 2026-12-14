"""Art-Net 4 receive diagnostics and an isolated, synthetic UDP test.

This module never transmits DMX onto a production network and does not
emulate a manufacturer's USB device or change its authorizations.
"""
from collections import OrderedDict
import ipaddress
import socket
import struct
import time

PORT = 6454
MAGIC = b"Art-Net\0"
POLL, REPLY, DMX = 0x2000, 0x2100, 0x5000
PROTOCOL = 14


def decode(data):
    """Return kind and validated metadata; reject truncated/invalid packets."""
    if len(data) < 10 or data[:8] != MAGIC:
        raise ValueError("Niepoprawny nagłówek Art-Net")
    op = int.from_bytes(data[8:10], "little")
    if op == REPLY:
        if len(data) < 207:
            raise ValueError("Skrócony ArtPollReply")
        return "reply", {"ip": socket.inet_ntoa(data[10:14])}
    if op not in (POLL, DMX):
        return "other", {"opcode": op}
    if len(data) < 14 or int.from_bytes(data[10:12], "big") < PROTOCOL:
        raise ValueError("Niepoprawna wersja lub długość Art-Net")
    if op == POLL:
        if data[12] & 0x20 and len(data) < 18:
            raise ValueError("Skrócony ArtPoll Targeted")
        return "poll", {}
    if len(data) < 18:
        raise ValueError("Skrócony ArtDMX")
    universe = int.from_bytes(data[14:16], "little")
    size = int.from_bytes(data[16:18], "big")
    if universe > 32767 or not 2 <= size <= 512 or size % 2 or len(data) < 18 + size:
        raise ValueError("Niepoprawna długość lub adres ArtDMX")
    return "dmx", {"universe": universe, "size": size, "sequence": data[12],
                   "levels": data[18:18 + size]}


def open_receiver(host, port=PORT):
    address = ipaddress.IPv4Address(host)
    if address.is_multicast or int(address) == 0xffffffff:
        raise ValueError("Wybierz lokalny adres IPv4 lub 0.0.0.0")
    if not isinstance(port, int) or not 0 <= port <= 65535:
        raise ValueError("Niepoprawny port UDP")
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        # Never silently share a port with the lighting controller on Windows.
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        sock.bind((str(address), port))
        sock.settimeout(.2)
        return sock
    except BaseException:
        sock.close()
        raise


class Streams:
    """Keep only timing metadata, keyed by source IPv4 and Art-Net Port-Address."""
    def __init__(self, limit=4096):
        self.seen = OrderedDict()
        self.limit = limit
        self.evicted = 0
        self.peer = self.universe = self.channels = self.last = None

    def observe(self, peer, universe, channels, now):
        key = (peer[0], universe)
        previous = self.seen.get(key)
        self.seen[key] = (now, channels, previous[2] + 1 if previous else 1)
        self.seen.move_to_end(key)
        if len(self.seen) > self.limit:
            self.seen.popitem(last=False)
            self.evicted += 1
        self.peer, self.universe, self.channels, self.last = peer, universe, channels, now

    def details(self, now, timeout):
        return [(ip, universe, "STALE" if now - stamp > timeout else "ACTIVE",
                 count, size, round((now - stamp) * 1000))
                for (ip, universe), (stamp, size, count) in self.seen.items()]

    def snapshot(self, now, timeout):
        silent = [key for key, (stamp, _, _) in self.seen.items() if now - stamp > timeout]
        return dict(active=len(self.seen) - len(silent), stale=len(silent),
                    silent=silent[:5], evicted=self.evicted, dmx_peer=self.peer,
                    universe=self.universe, channels=self.channels,
                    age=None if self.last is None else round(now - self.last, 1))


def export_streams(path, rows):
    import csv
    with path.open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream, delimiter=";")
        writer.writerow(["source_ipv4", "universe", "status", "frames", "channels", "age_ms"])
        writer.writerows(rows)


def receive(host, stop, report, port=PORT, stale_after=3.0, details_request=None):
    """Passive UDP monitor. Does not reply to ArtPoll or forward DMX."""
    counts = dict(poll=0, reply=0, dmx=0, invalid=0, other=0)
    last_peer = None
    streams = Streams()
    next_report = 0
    with open_receiver(host, port) as sock:
        endpoint = sock.getsockname()
        def snapshot(now, final=False):
            summary = streams.snapshot(now, stale_after)
            requested = details_request is not None and details_request.is_set()
            if requested or final:
                if requested:
                    details_request.clear()
                summary["rows"] = streams.details(now, stale_after)
                summary["requested"] = requested
            if summary["active"]:
                status = "PARTIAL" if summary["stale"] else "STREAMING"
            elif summary["stale"]:
                status = "STALE"
            else:
                status = "DISCOVERY" if counts["poll"] or counts["reply"] else "WAITING"
            report(dict(counts, endpoint=endpoint, status=status, peer=last_peer, **summary))
        snapshot(time.monotonic())
        while not stop.is_set():
            try:
                packet, peer = sock.recvfrom(65535)
            except socket.timeout:
                pass
            else:
                try:
                    kind, info = decode(packet)
                except ValueError:
                    counts["invalid"] += 1
                else:
                    counts[kind] += 1
                    last_peer = peer
                    if kind == "dmx":
                        streams.observe(peer, info["universe"], info["size"], time.monotonic())
            now = time.monotonic()
            if now >= next_report:
                snapshot(now)
                next_report = now + .25
        snapshot(time.monotonic(), final=True)


def probe_node(host, target, timeout=3.0, *, port=PORT, source_port=PORT):
    """Send one ArtPoll to an explicitly selected node, never broadcast or DMX."""
    address = ipaddress.IPv4Address(target)
    if address.is_multicast or address.is_unspecified or int(address) == 0xffffffff or address.is_reserved:
        raise ValueError("Podaj adres unicast IPv4 urządzenia testowego")
    target = str(address)
    if timeout <= 0:
        raise ValueError("Niepoprawny timeout ArtPoll")
    with open_receiver(host, source_port) as sock:
        sock.sendto(_test_poll(), (target, port))
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                packet, peer = sock.recvfrom(65535)
            except socket.timeout:
                continue
            if peer[0] != target:
                continue
            try:
                kind, info = decode(packet)
            except ValueError:
                continue
            if kind == "reply":
                return f"PASS • ArtPollReply od {peer[0]} • IP node: {info['ip']}"
    raise TimeoutError("Brak ArtPollReply od " + target + ". Sprawdź adres, interfejs, zaporę i node.")


def _test_poll():
    return MAGIC + struct.pack("<H", POLL) + struct.pack(">H", PROTOCOL) + bytes(10)


def _test_reply():
    # Synthetic loopback identity, not a production or manufacturer node.
    packet = bytearray(239)
    packet[:10] = MAGIC + struct.pack("<H", REPLY)
    packet[10:14] = socket.inet_aton("127.0.0.1")
    packet[14:16] = struct.pack("<H", PORT)
    packet[17] = 1
    packet[24] = 0
    packet[26:26 + 12] = b"USB Test Lab"
    packet[44:44 + 12] = b"USB Test Lab"
    packet[172:174] = b"\x00\x01"
    packet[174] = 0x80  # simulated output, no physical port
    packet[190] = 0     # universe 0
    packet[207:211] = socket.inet_aton("127.0.0.1")
    packet[211] = 1
    return bytes(packet)


def _test_dmx(universe=0, levels=b"\x00\x00"):
    return (MAGIC + struct.pack("<H", DMX) + struct.pack(">H", PROTOCOL)
            + b"\x01\x00" + struct.pack("<H", universe)
            + struct.pack(">H", len(levels)) + levels)


def selftest():
    """Exercise initialization, poll/reply and DMX receipt on private loopback sockets."""
    with open_receiver("127.0.0.1", 0) as node, open_receiver("127.0.0.1", 0) as controller:
        node.settimeout(2)
        controller.settimeout(2)
        controller.sendto(_test_poll(), node.getsockname())
        packet, peer = node.recvfrom(2048)
        if decode(packet)[0] != "poll" or peer != controller.getsockname():
            raise RuntimeError("ArtPoll: FAIL")
        node.sendto(_test_reply(), peer)
        packet, peer = controller.recvfrom(2048)
        if decode(packet) != ("reply", {"ip": "127.0.0.1"}) or peer != node.getsockname():
            raise RuntimeError("ArtPollReply: FAIL")
        levels = bytes(range(16))
        controller.sendto(_test_dmx(17, levels), node.getsockname())
        packet, peer = node.recvfrom(2048)
        kind, info = decode(packet)
        if kind != "dmx" or info["universe"] != 17 or info["levels"] != levels or peer != controller.getsockname():
            raise RuntimeError("ArtDMX: FAIL")
    return "PASS • UDP bind / ArtPoll / ArtPollReply / ArtDMX • tylko loopback"
