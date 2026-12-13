"""Read-only inventory of localhost TCP/UDP endpoints; no packet payloads."""
from datetime import datetime, timezone
import ipaddress
import socket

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
