"""Read-only inventory of localhost TCP/UDP endpoints; no packet payloads."""
from datetime import datetime, timezone
from collections import defaultdict, deque
from copy import deepcopy
import errno
import ipaddress
import socket
import time

import psutil


def address_kind(host):
    """Classify literal addresses, including IPv4-mapped IPv6."""
    try:
        ip = ipaddress.ip_address(host.split("%", 1)[0])
        ip = getattr(ip, "ipv4_mapped", None) or ip
        if ip.is_loopback:
            return "loopback"
        if ip.is_unspecified:
            return "wildcard"
    except (ValueError, AttributeError):
        pass
    return "other"


def endpoint(addr):
    if not addr:
        return ""
    host, port = addr[:2]
    return f"[{host}]:{port}" if ":" in host else f"{host}:{port}"


def classify(conn):
    """Return a metadata row or None for connections unrelated to localhost."""
    if conn.type not in (socket.SOCK_STREAM, socket.SOCK_DGRAM) or not conn.laddr:
        return None
    if conn.family not in (socket.AF_INET, socket.AF_INET6):
        return None
    protocol = "TCP" if conn.type == socket.SOCK_STREAM else "UDP"
    local = address_kind(conn.laddr[0])
    remote = address_kind(conn.raddr[0]) if conn.raddr else None
    listening = protocol == "TCP" and conn.status == psutil.CONN_LISTEN
    if "loopback" in (local, remote):
        scope = "loopback"
    elif local == "wildcard" and (listening or (protocol == "UDP" and not conn.raddr)):
        scope = "wildcard"
    else:
        return None
    return dict(protocol=protocol, family="IPv6" if conn.family == socket.AF_INET6 else "IPv4",
                local=endpoint(conn.laddr), remote=endpoint(conn.raddr),
                state=conn.status if protocol == "TCP" else ("CONNECTED" if conn.raddr else "BOUND"),
                scope=scope, pid=conn.pid)


def snapshot(connections=None, process_name=None):
    """One observed snapshot; wildcard binds may also accept non-local traffic."""
    if connections is None:
        connections = psutil.net_connections(kind="inet")
    if process_name is None:
        process_name = lambda pid: psutil.Process(pid).name()
    names = {}
    rows = []
    for conn in connections:
        row = classify(conn)
        if row is None:
            continue
        pid = row["pid"]
        if pid not in names:
            try:
                names[pid] = process_name(pid) if pid is not None else ""
            except (psutil.Error, OSError):
                names[pid] = ""
        row["process"] = names[pid] or ""
        rows.append(row)
    rows.sort(key=lambda r: (r["scope"], r["protocol"], r["family"], r["local"],
                             r["remote"], r["pid"] if r["pid"] is not None else -1))
    return dict(schema=1, observed_at=datetime.now(timezone.utc).isoformat(),
                rows=rows, note="Endpoint metadata only; wildcard is not loopback-only. "
                                     "Short-lived or inaccessible sockets may be absent.")


def matching_rows(report, query="", protocol="Wszystkie", include_wildcard=True):
    query = query.strip().casefold()
    return [row for row in report["rows"]
            if (include_wildcard or row["scope"] != "wildcard")
            and (protocol == "Wszystkie" or row["protocol"] == protocol)
            and (not query or query in " ".join(str(v) for v in row.values()).casefold())]


def _row_key(row):
    return tuple(row[k] for k in ("protocol", "family", "local", "remote", "scope", "pid"))


def diff_snapshots(previous, current):
    """Compare observed rows, preserving multiplicity and treating metadata changes separately."""
    if previous is None:
        return []
    before, after = defaultdict(list), defaultdict(list)
    for row in previous["rows"]:
        before[_row_key(row)].append(row)
    for row in current["rows"]:
        after[_row_key(row)].append(row)
    events = []

    def emit(kind, old, new):
        events.append(dict(observed_at=current["observed_at"], kind=kind, before=old, after=new))

    for key in sorted(before.keys() | after.keys(), key=repr):
        old = list(before[key])
        new = list(after[key])
        remaining = []
        for row in old:
            if row in new:
                new.remove(row)
            else:
                remaining.append(row)
        for old_row, new_row in zip(remaining, new):
            emit("changed", old_row, new_row)
        for row in remaining[len(new):]:
            emit("disappeared", row, None)
        for row in new[len(remaining):]:
            emit("appeared", None, row)
    return events


class SnapshotComparison:
    """Explicit A/B observations independent of rolling history and filters."""
    def __init__(self):
        self.clear()

    def clear(self):
        self.baseline = self.after = None
        self.changes = []

    def capture(self, slot, report):
        if slot == "A":
            self.baseline = deepcopy(report)
            self.after = None
            self.changes = []
        elif slot == "B":
            if self.baseline is None:
                raise ValueError("Capture A first")
            self.after = deepcopy(report)
            self.changes = diff_snapshots(self.baseline, self.after)
        else:
            raise ValueError("Expected A or B")

    def matching(self, query="", kind="all", protocol="Wszystkie", include_wildcard=True):
        query = query.strip().casefold()
        result = []
        for event in self.changes:
            if kind != "all" and event["kind"] != kind:
                continue
            rows = [row for row in (event["before"], event["after"]) if row is not None]
            if any((include_wildcard or row["scope"] != "wildcard")
                   and (protocol == "Wszystkie" or row["protocol"] == protocol)
                   and (not query or query in " ".join(str(v) for v in row.values()).casefold())
                   for row in rows):
                result.append(event)
        return result

    def report(self):
        if self.baseline is None:
            return None
        counts = {kind: sum(event["kind"] == kind for event in self.changes)
                  for kind in ("appeared", "disappeared", "changed")}
        return deepcopy(dict(schema=1, baseline=self.baseline, after=self.after,
                             complete=self.after is not None, changes=self.changes,
                             counts=counts,
                             note="Temporal association only, not proof of device ownership. "
                                  "Endpoint metadata only; short-lived or inaccessible sockets may be absent."))


class History:
    def __init__(self, limit=1000):
        if limit < 1:
            raise ValueError("History limit must be positive")
        self.events = deque(maxlen=limit)
        self.previous = None
        self.dropped = 0

    def observe(self, report):
        changes = diff_snapshots(self.previous, report)
        self.previous = report
        self.dropped += max(0, len(self.events) + len(changes) - self.events.maxlen)
        self.events.extend(changes)
        return changes

    def clear(self):
        """Retain the latest baseline, clear only displayed history."""
        self.events.clear()
        self.dropped = 0


def _read_exact(sock, length):
    data = bytearray()
    while len(data) < length:
        chunk = sock.recv(length - len(data))
        if not chunk:
            raise OSError("Unexpected TCP EOF")
        data.extend(chunk)
    return bytes(data)


def self_test(family, protocol):
    """Exercise only sockets owned by this test, bound on an OS-assigned loopback port."""
    if family not in (socket.AF_INET, socket.AF_INET6) or protocol not in ("TCP", "UDP"):
        raise ValueError("Unsupported loopback test")
    host = "127.0.0.1" if family == socket.AF_INET else "::1"
    kind = socket.SOCK_STREAM if protocol == "TCP" else socket.SOCK_DGRAM
    message = b"USBMON-LAB-PING-v1"
    response = b"USBMON-LAB-PONG-v1"
    row = dict(family="IPv4" if family == socket.AF_INET else "IPv6",
               protocol=protocol, address=host, port=None, status="error", elapsed_ms=None, detail="")
    start = time.perf_counter()
    unsupported = {errno.EAFNOSUPPORT, errno.EPROTONOSUPPORT, errno.EADDRNOTAVAIL, 10047, 10043, 10049}
    try:
        with socket.socket(family, kind) as server:
            server.settimeout(1)
            server.bind((host, 0))
            row["port"] = server.getsockname()[1]
            if protocol == "TCP":
                server.listen(1)
            with socket.socket(family, kind) as client:
                client.settimeout(1)
                client.connect(server.getsockname())
                if protocol == "TCP":
                    with server.accept()[0] as peer:
                        peer.settimeout(1)
                        client.sendall(message)
                        if _read_exact(peer, len(message)) != message:
                            raise OSError("Unexpected TCP request")
                        peer.sendall(response)
                        actual = _read_exact(client, len(response))
                else:
                    client.send(message)
                    actual_request, peer = server.recvfrom(1024)
                    if actual_request != message or peer != client.getsockname():
                        raise OSError("Unexpected UDP request")
                    server.sendto(response, peer)
                    actual = client.recv(1024)
                if actual != response:
                    raise OSError("Unexpected response")
        row.update(status="pass", detail="PING / PONG")
    except OSError as exc:
        # Only unavailable address/protocol errors before bind are treated as unsupported.
        if row["port"] is None and (exc.errno in unsupported or getattr(exc, "winerror", None) in unsupported):
            row["status"] = "unavailable"
        row["detail"] = str(exc)
    row["elapsed_ms"] = round((time.perf_counter() - start) * 1000, 2)
    return row


def self_test_all():
    return [self_test(family, protocol)
            for family in (socket.AF_INET, socket.AF_INET6)
            for protocol in ("TCP", "UDP")]
