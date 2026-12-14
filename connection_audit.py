"""Read-only diagnostic archive inspection. Never extracts or replays captures."""
import json
import struct
import zipfile
from pathlib import PurePosixPath

MAX_ENTRIES = 2000
MAX_METADATA = 4 * 1024 * 1024
MAX_TOTAL_METADATA = 16 * 1024 * 1024
NUMERIC_CAP = 1 << 53


def safe_count(value):
    return value if type(value) is int and 0 <= value <= NUMERIC_CAP else 0


def clean(value):
    return " ".join(str(value or "").split())[:160]


def read_pcap_type(z, item):
    with z.open(item) as stream:
        head = stream.read(24)
    if len(head) != 24:
        return None
    if head[:4] in (b"\xd4\xc3\xb2\xa1", b"\x4d\x3c\xb2\xa1"):
        endian = "<"
    elif head[:4] in (b"\xa1\xb2\xc3\xd4", b"\xa1\xb2\x3c\x4d"):
        endian = ">"
    else:
        return None
    return struct.unpack_from(endian + "I", head, 20)[0] & 0xffff


def audit(path):
    devices = set()
    sessions = {"pnp": 0, "data": 0, "empty": 0, "invalid": 0}
    totals = dict(packets=0, rx=0, tx=0, truncated=0)
    captures = dict(usb=0, other=0, manifest=0)
    skipped = 0
    remaining = MAX_TOTAL_METADATA
    with zipfile.ZipFile(path) as z:
        entries = z.infolist()
        if len(entries) > MAX_ENTRIES:
            raise ValueError("Archiwum zawiera zbyt wiele wpisów.")
        names = {x.filename for x in entries}
        if len(names) != len(entries):
            raise ValueError("Archiwum zawiera powtarzające się nazwy.")
        for item in entries:
            name = PurePosixPath(item.filename)
            if item.is_dir() or name.is_absolute() or ".." in name.parts or "\\" in item.filename:
                continue
            if name.suffix.lower() == ".pcap":
                kind = read_pcap_type(z, item)
                captures["usb" if kind == 249 else "other"] += 1
                continue
            if name.suffix.lower() == ".pcapng":
                captures["other"] += 1
                continue
            is_session = name.suffix.lower() == ".jsonl" and "sessions" in name.parts
            is_manifest = name.suffix.lower() == ".json" and "captures" in name.parts
            is_profile = name.suffix.lower() == ".json" and (name.name == "device.json" or
                         (len(name.parts) == 1 and name.name[:2] == "20"))
            if not (is_session or is_manifest or is_profile):
                continue
            if item.file_size > MAX_METADATA or item.file_size > remaining:
                skipped += 1
                continue
            remaining -= item.file_size
            try:
                if item.flag_bits & 1:
                    skipped += 1
                    continue
                with z.open(item) as stream:
                    raw = stream.read(MAX_METADATA + 1)
                if len(raw) > MAX_METADATA:
                    skipped += 1
                    continue
                if is_session:
                    lines = raw.splitlines()
                    if not lines:
                        raise ValueError("empty")
                    first = json.loads(lines[0])
                    if not isinstance(first, dict) or first.get("event") != "start":
                        raise ValueError("header")
                    data = False
                    for line in lines[1:]:
                        event = json.loads(line)
                        if not isinstance(event, dict):
                            raise ValueError("event")
                        if event.get("event") in ("rx", "tx") and isinstance(event.get("hex"), str):
                            if bytes.fromhex(event["hex"]):
                                data = True
                    sessions["data" if data else ("empty" if first.get("baud") else "pnp")] += 1
                    d = first.get("device")
                else:
                    d = json.loads(raw)
                    if is_manifest:
                        if not isinstance(d, dict):
                            raise ValueError("manifest")
                        # Report only manifests with a matching PCAP filename.
                        if str(name.with_suffix(".pcap")) in names:
                            captures["manifest"] += 1
                            for field in totals:
                                totals[field] += safe_count(d.get(field))
                        continue
                if isinstance(d, dict) and d.get("name"):
                    devices.add(tuple(clean(d.get(k)) for k in ("name", "category", "service", "status", "port")))
            except (ValueError, TypeError, UnicodeError, OSError, RuntimeError, zipfile.BadZipFile):
                if is_session:
                    sessions["invalid"] += 1
                else:
                    skipped += 1
    return dict(devices=sorted(devices), sessions=sessions, captures=captures, totals=totals, skipped=skipped)


def format_report(info):
    sessions, captures, totals = info["sessions"], info["captures"], info["totals"]
    lines = ["RAPORT ARCHIWUM • analiza tylko do odczytu",
             "Profile urządzeń (bez numerów seryjnych):"]
    lines.extend(f"• {name} | {category or '—'} | {service or '—'} | PnP: {status or '—'} | COM: {port or 'brak'}"
                 for name, category, service, status, port in info["devices"][:30])
    if not info["devices"]:
        lines.append("• brak profili")
    lines += [f"Sesje PnP bez danych: {sessions['pnp']}",
              f"Sesje RX/TX: {sessions['data']} | COM bez danych: {sessions['empty']} | błędne: {sessions['invalid']}",
              f"PCAP USB: {captures['usb']} | pozostałe/nieustalone PCAP: {captures['other']}",
              f"Metadane {captures['manifest']} nagrań: {totals['packets']} pakietów | RX {totals['rx']} B | TX {totals['tx']} B | skrócone {totals['truncated']}",
              f"Pominięte metadane: {info['skipped']}"]
    if not sessions["data"]:
        lines.append("Brak danych sesji do odtworzenia przez TCP/COM; sam wpis PnP nie zapewnia funkcji sprzętowych.")
    lines.append("Dane PCAP USB i status PnP nie są dowodem wyjścia Art-Net ani dostępności parametrów.")
    lines.append("Następny krok: uruchom Test lokalny, następnie ArtPoll do rzeczywistego node'a lub pasywny odbiór ArtDMX.")
    return "\n".join(lines)


def endpoint_report(path):
    """Read endpoint metadata; a UDP bind does not establish packet transmission."""
    with open(path, "rb") as file:
        raw = file.read(MAX_METADATA + 1)
    if len(raw) > MAX_METADATA:
        raise ValueError("Raport jest zbyt duży.")
    report = json.loads(raw)
    if not isinstance(report, dict) or not isinstance(report.get("rows"), list):
        raise ValueError("Niepoprawny format raportu gniazd.")
    if len(report["rows"]) > 50000:
        raise ValueError("Raport zawiera zbyt wiele rekordów.")
    owners = set()
    for row in report["rows"]:
        if not isinstance(row, dict) or str(row.get("protocol")).upper() != "UDP":
            continue
        endpoint = str(row.get("local") or "")
        if endpoint.rsplit(":", 1)[-1] != "6454" or ":" not in endpoint:
            continue
        owners.add((clean(endpoint), clean(row.get("process")), clean(row.get("state"))))
    return dict(observed_at=clean(report.get("observed_at")), rows=len(report["rows"]), owners=sorted(owners))


def compare_endpoints(first, second):
    before, after = endpoint_report(first), endpoint_report(second)
    lines = ["PORÓWNANIE GNIAZD UDP 6454 • analiza tylko do odczytu"]
    for title, report in (("PRZED", before), ("PO", after)):
        lines.append(f"{title} {report['observed_at']} | {report['rows']} rekordów")
        lines.extend(f"• {endpoint} | {process or 'proces nieznany'} | {state or 'stan nieznany'}"
                     for endpoint, process, state in report["owners"])
        if not report["owners"]:
            lines.append("• brak widocznego gniazda UDP 6454")
    if not before["owners"] and after["owners"]:
        lines.append("WYNIK: pojawiło się gniazdo UDP 6454.")
    elif before["owners"] and not after["owners"]:
        lines.append("WYNIK: gniazdo UDP 6454 nie jest już widoczne.")
    else:
        lines.append("WYNIK: " + ("bez zmiany właścicieli" if before["owners"] == after["owners"] else "zmienił się adres lub właściciel"))
    lines.append("BOUND oznacza otwarte gniazdo, nie przesyłanie ArtDMX.")
    lines.append("Jeżeli port zajmuje kontroler, uruchom monitor na drugim komputerze; nie wymuszaj współdzielenia portu.")
    return "\n".join(lines)
