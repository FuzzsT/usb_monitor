"""Stateful synthetic device for localhost development and QA.

The wire protocol is deliberately LAB-prefixed and fixed. The server only binds
an OS-selected loopback port. It is not a vendor-device or authentication emulator.
"""
from collections import deque
from datetime import datetime, timezone
import socket
import threading
import time


COMMANDS = ("PING", "STATUS", "START", "NEXT", "STOP", "RESET")
MAX_LINE = 64


class LabState:
    def __init__(self):
        self.active = False
        self.sequence = 0
        self.requests = 0
        self.errors = 0
        self.events = deque(maxlen=100)
        self.lock = threading.Lock()

    def handle(self, message):
        command = next((cmd for cmd in COMMANDS if message == ("LAB:" + cmd + "\n").encode("ascii")), None)
        with self.lock:
            self.requests += 1
            if command == "PING":
                reply = "LAB:PONG"
            elif command == "STATUS":
                reply = "LAB:STATUS " + ("ACTIVE" if self.active else "IDLE")
            elif command == "START":
                self.active = True
                reply = "LAB:ACTIVE"
            elif command == "STOP":
                self.active = False
                reply = "LAB:IDLE"
            elif command == "RESET":
                self.active = False
                self.sequence = 0
                reply = "LAB:RESET OK"
            elif command == "NEXT" and self.active:
                self.sequence += 1
                reply = f"LAB:VALUE {self.sequence}"
            elif command == "NEXT":
                reply = "LAB:ERROR NOT_ACTIVE"
            else:
                reply = "LAB:ERROR INVALID_COMMAND"
            if reply.startswith("LAB:ERROR"):
                self.errors += 1
            self.events.append(dict(at=datetime.now(timezone.utc).isoformat(),
                                    command=command or "INVALID", reply=reply))
            return (reply + "\n").encode("ascii")

    def snapshot(self):
        with self.lock:
            return dict(state="ACTIVE" if self.active else "IDLE", sequence=self.sequence,
                        requests=self.requests, errors=self.errors, events=list(self.events))


def read_line(sock, stop=None, timeout=1.0):
    """Read one bounded newline-framed message, with an absolute time limit."""
    end = time.monotonic() + timeout
    data = bytearray()
    while len(data) <= MAX_LINE and (stop is None or not stop.is_set()):
        remaining = end - time.monotonic()
        if remaining <= 0:
            return b""
        sock.settimeout(min(.2, remaining))
        try:
            chunk = sock.recv(MAX_LINE + 1 - len(data))
        except socket.timeout:
            continue
        if not chunk:
            return b""
        data.extend(chunk)
        if b"\n" in data:
            return bytes(data) if len(data) <= MAX_LINE and data.endswith(b"\n") and data.count(b"\n") == 1 else b""
        if len(data) >= MAX_LINE:
            return b""
    return b""


class LabServer:
    def __init__(self, protocol="TCP", family="IPv4", delay_ms=0):
        if protocol not in ("TCP", "UDP") or family not in ("IPv4", "IPv6"):
            raise ValueError("Choose TCP/UDP and IPv4/IPv6.")
        if type(delay_ms) is not int or not 0 <= delay_ms <= 2000:
            raise ValueError("Delay must be 0–2000 ms.")
        self.protocol = protocol
        self.family = family
        self.delay_ms = delay_ms
        self.state = LabState()
        self.stop = threading.Event()
        self.sock = None
        self.thread = None
        self.address = None
        self.failure = None
        self.af = socket.AF_INET if family == "IPv4" else socket.AF_INET6
        self.kind = socket.SOCK_STREAM if protocol == "TCP" else socket.SOCK_DGRAM

    @property
    def running(self):
        return self.thread is not None and self.thread.is_alive() and not self.stop.is_set()

    def start(self):
        if self.thread is not None or self.stop.is_set():
            raise RuntimeError("Create a new lab server for each session.")
        host = "127.0.0.1" if self.af == socket.AF_INET else "::1"
        sock = socket.socket(self.af, self.kind)
        try:
            sock.bind((host, 0))
            if self.protocol == "TCP":
                sock.listen(4)
            sock.settimeout(.2)
            self.address = sock.getsockname()
            self.sock = sock
            self.thread = threading.Thread(target=self._serve, name="localhost-lab", daemon=True)
            self.thread.start()
        except BaseException:
            sock.close()
            self.sock = None
            raise
        return self.address

    def _serve(self):
        try:
            while not self.stop.is_set():
                try:
                    if self.protocol == "TCP":
                        peer, _ = self.sock.accept()
                        with peer:
                            try:
                                message = read_line(peer, self.stop)
                                if self.stop.is_set():
                                    break
                                reply = self.state.handle(message)
                                if self.stop.wait(self.delay_ms / 1000):
                                    break
                                peer.settimeout(.2)
                                peer.sendall(reply)
                            except (OSError, TimeoutError):
                                # One disconnected client must not stop the listening socket.
                                continue
                    else:
                        message, addr = self.sock.recvfrom(65535)
                        reply = self.state.handle(message if len(message) <= MAX_LINE else b"")
                        if self.stop.wait(self.delay_ms / 1000):
                            break
                        try:
                            self.sock.sendto(reply, addr)
                        except OSError:
                            continue
                except socket.timeout:
                    continue
        except OSError as exc:
            if not self.stop.is_set():
                self.failure = str(exc)
        finally:
            self.stop.set()
            if self.sock is not None:
                self.sock.close()

    def request(self, command):
        """Fixed lab commands only, addressed to this instance's own bound port."""
        if command not in COMMANDS:
            raise ValueError("Invalid lab command.")
        if not self.running:
            raise RuntimeError("Lab server is not running.")
        payload = ("LAB:" + command + "\n").encode("ascii")
        with socket.socket(self.af, self.kind) as client:
            client.settimeout(4)
            client.connect(self.address)
            if self.protocol == "TCP":
                client.sendall(payload)
                reply = read_line(client, timeout=4)
            else:
                client.send(payload)
                reply = client.recv(MAX_LINE + 1)
            if not reply.startswith(b"LAB:") or not reply.endswith(b"\n") or len(reply) > MAX_LINE:
                raise OSError("Invalid or incomplete LAB response.")
            return reply.decode("ascii").strip()

    def close(self):
        self.stop.set()
        if self.thread is not None:
            self.thread.join(.8)
        if self.sock is not None:
            self.sock.close()
        if self.thread is not None and self.thread.is_alive():
            self.thread.join(.5)
