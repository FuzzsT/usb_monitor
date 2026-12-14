import ctypes as c
import json
import os
import struct
import subprocess
import time
import uuid
from pathlib import Path


def adapters(include_virtual=False):
    script = r"""
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[System.Text.UTF8Encoding]::new($false)
$items = foreach ($a in Get-NetAdapter -Physical) {
    [pscustomobject]@{
        name=$a.Name
        id=$a.PnPDeviceID
        guid=[string]$a.InterfaceGuid
        media=[int]$a.NdisPhysicalMedium
        status=[string]$a.Status
        mac=$a.MacAddress
        permanent=[string]$a.PermanentAddress
        virtual=[bool]$a.Virtual
    }
}
ConvertTo-Json -Compress -InputObject @($items)
"""
    if include_virtual:
        script = script.replace("Get-NetAdapter -Physical","Get-NetAdapter -IncludeHidden")
    proc = subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-Command",script],
                          capture_output=True, timeout=30, creationflags=subprocess.CREATE_NO_WINDOW)
    if proc.returncode:
        raise RuntimeError(proc.stderr.decode("utf8","replace")[:400])
    items = json.loads(proc.stdout.decode("utf-8-sig"))
    for item in items:
        if item and item.get("guid"):
            item["guid"] = str(uuid.UUID(item["guid"]))
    return sorted((a for a in items if a and a.get("guid")), key=lambda a: a["guid"])


def connect(adapter, profile, ssid):
    if adapter["media"] not in (1,9) or not profile or not ssid or len(ssid.encode("utf8"))>32:
        raise ValueError("Wymagana karta Wi-Fi i istniejący profil Windows z SSID.")
    if not any(a["guid"] == adapter["guid"] and a["name"] == adapter["name"] and a["id"] == adapter["id"]
               for a in adapters()):
        raise RuntimeError("Karta zmieniła się. Odśwież listę.")
    result = subprocess.run(["netsh.exe","wlan","connect","name="+profile,"ssid="+ssid,
                             "interface="+adapter["name"]], capture_output=True, timeout=20,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode:
        raise RuntimeError("Windows odrzucił połączenie. Sprawdź profil, SSID i uprawnienia. " +
                           result.stdout.decode("oem","replace")[:240])
    for _ in range(10):
        time.sleep(1)
        if current_ssid(adapter["guid"]) == ssid.encode("utf8"):
            return "Potwierdzono połączenie z " + ssid + " na " + adapter["name"]
    return "Nie potwierdzono SSID. Sprawdź zasięg, profil Windows i uprawnienia lokalizacji."


def current_ssid(guid):
    # Prefix of WLAN_CONNECTION_ATTRIBUTES through wlanAssociationAttributes.dot11Ssid
    class Connection(c.Structure):
        _fields_ = [("state",c.c_uint32),("mode",c.c_uint32),("profile",c.c_wchar*256),
                    ("length",c.c_uint32),("ssid",c.c_ubyte*32)]
    wlan = c.WinDLL("wlanapi.dll")
    handle, version = c.c_void_p(), c.c_uint32()
    if wlan.WlanOpenHandle(2,None,c.byref(version),c.byref(handle)):
        return None
    data, length = c.c_void_p(), c.c_uint32()
    try:
        ident = (c.c_uint32*4).from_buffer_copy(uuid.UUID(guid).bytes_le)
        if wlan.WlanQueryInterface(handle,c.byref(ident),7,None,c.byref(length),c.byref(data),None):
            return None
        if data and length.value>=c.sizeof(Connection):
            info = Connection.from_address(data.value)
            if info.state==1 and info.length<=32:
                return bytes(info.ssid[:info.length])
    finally:
        if data:
            wlan.WlanFreeMemory(data)
        wlan.WlanCloseHandle(handle,None)


def pcap_header(link):
    return struct.pack("<IHHIIII", 0xa1b2c3d4, 2, 4, 0, 0, 262144, link)


def _record_lengths(block, snaplen):
    if len(block) != 16:
        raise ValueError("Niepełny nagłówek pakietu")
    _, usec, size, original = struct.unpack("<IIII", block)
    if usec >= 1000000 or size > min(original, snaplen, 16777216):
        raise ValueError("Niepoprawne metadane rekordu PCAP")
    return size, original


def _records(path, links):
    with path.open("rb") as file:
        header = file.read(24)
        if len(header) != 24 or header[:8] != pcap_header(1)[:8]:
            raise ValueError("Niepoprawny nagłówek PCAP")
        snaplen, link = struct.unpack_from("<II", header, 16)
        if not snaplen or link not in links:
            raise ValueError("Błędny snaplen lub nieobsługiwany typ PCAP")
        while block := file.read(16):
            size, original = _record_lengths(block, snaplen)
            data = file.read(size)
            if len(data) != size:
                raise ValueError("Ucięty rekord PCAP")
            sec, usec = struct.unpack_from("<II", block)
            yield data, size < original, sec * 1_000_000 + usec


def verify(path):
    count = truncated = 0
    for _, short, _ in _records(path, (1, 249)):
        count += 1
        truncated += short
    return count, truncated


def capture(adapter, path, stop, report):
    dll = Path(os.environ["SystemRoot"]) / "System32" / "Npcap" / "wpcap.dll"
    if not dll.is_file():
        raise RuntimeError("Zainstaluj Npcap zgodny z architekturą programu, np. z instalatorem Wireshark.")
    api = c.CDLL(str(dll))
    ptr = c.c_void_p
    def function(name, result, *args):
        f = getattr(api, "pcap_"+name)
        f.argtypes, f.restype = args, result
        return f
    error = c.create_string_buffer(256)
    device = ("\\Device\\NPF_{" + str(uuid.UUID(adapter["guid"])).upper() + "}").encode()
    handle = function("open_live",ptr,c.c_char_p,c.c_int,c.c_int,c.c_int,c.c_char_p)(
        device,262144,0,100,error)
    if not handle:
        raise RuntimeError(error.value.decode(errors="replace") or "Brak dostępu do Npcap")
    class Stats(c.Structure):
        _fields_ = [(name, c.c_uint32) for name in ("received","dropped","ifdrop","captured")]
    dropped = None
    try:
        if function("setnonblock",c.c_int,ptr,c.c_int,c.c_char_p)(handle,1,error)<0:
            raise RuntimeError(error.value.decode(errors="replace"))
        link = function("datalink",c.c_int,ptr)(handle)
        if link != 1:
            raise ValueError("Wybrany interfejs nie udostępnia ramek Ethernet.")
        read = function("next_ex",c.c_int,ptr,c.POINTER(ptr),c.POINTER(ptr))
        hdr, data = ptr(), ptr()
        start = last = time.monotonic()
        count = 0
        with path.open("xb") as file:
            file.write(pcap_header(link))
            report("REC PCAP • " + adapter["name"])
            while not stop.is_set() and time.monotonic()-start<1800 and file.tell()<1024**3:
                code = read(handle,c.byref(hdr),c.byref(data))
                if code < 0:
                    raise RuntimeError("Przerwano odczyt Npcap. Sprawdź kartę i plik " + path.name)
                if code == 0:
                    stop.wait(.01)
                else:
                    # Npcap on Windows x64 uses two 32-bit longs for timeval.
                    block = c.string_at(hdr,16)
                    size = struct.unpack_from("<I",block,8)[0]
                    if size>262144:
                        raise ValueError("Niepoprawny rozmiar ramki")
                    file.write(block)
                    file.write(c.string_at(data,size))
                    count += 1
                if time.monotonic()-last >= 1:
                    file.flush()
                    last = time.monotonic()
                    report(f"REC PCAP • {count} pakietów • {file.tell()/1048576:.1f} MiB")
        stats = Stats()
        if function("stats",c.c_int,ptr,c.POINTER(Stats))(handle,c.byref(stats)) == 0:
            dropped = stats.dropped
    finally:
        function("close",None,ptr)(handle)
    count, short = verify(path)
    path.with_suffix(".json").write_text(json.dumps(dict(adapter=adapter, packets=count,
        truncated=short, dropped=dropped), indent=2), encoding="utf8")
    if not count:
        raise ValueError("Pusty PCAP. Sprawdź wybraną kartę i czy płynie przez nią ruch.")
    return f"{path.name} • {count} pakietów • skrócone {short} • utracone wg Npcap {dropped if dropped is not None else '?'}"


def usbtool():
    for base in dict.fromkeys(os.environ.get(key) for key in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)")):
        if not base:
            continue
        for sub in ("USBPcap","Wireshark/extcap","Wireshark"):
            path = Path(base) / sub / "USBPcapCMD.exe"
            if path.is_file():
                return str(path)
    raise RuntimeError("Zainstaluj USBPcap z USBPcapCMD.exe w Program Files i uruchom ponownie Windows.")


def usbchoices():
    import re
    def output(*args):
        p = subprocess.run([usbtool(), *args],capture_output=True,timeout=10,
                           creationflags=subprocess.CREATE_NO_WINDOW)
        return p.stdout.decode("utf8","replace")
    hubs = re.findall(r"\{value=(\\\\\.\\USBPcap\d+)\}", output("--extcap-interfaces"), re.I)
    items = []
    for hub in hubs:
        config = output("--extcap-interface",hub,"--extcap-config")
        for line in config.splitlines():
            match = re.search(r"\{value=(\d+)\}\{display=([^}]+)\}\{enabled=true\}",line)
            if match:
                items.append((hub,int(match[1]),match[2]))
            elif items and "{enabled=false}" in line:
                child = re.search(r"\{display=([^}]+)\}.*\{parent=(\d+)\}",line)
                if child and items[-1][:2] == (hub,int(child[2])):
                    items[-1] = (hub,int(child[2]),items[-1][2]+" / "+child[1])
    return items


def usbpacket(block, data, address):
    if len(block)!=16 or len(data)<27 or len(data)!=struct.unpack_from("<I",block,8)[0]:
        raise ValueError("Błędny rekord USBPcap")
    if struct.unpack_from("<H",data,19)[0]!=address:
        raise ValueError("Nieoczekiwany adres USB. Zatrzymano zapis.")


def usb_counts(data):
    if len(data)<27:
        raise ValueError("Krótki nagłówek USBPcap")
    offset = struct.unpack_from("<H",data)[0]
    declared = struct.unpack_from("<I",data,23)[0]
    if offset < 27 or offset>len(data):
        raise ValueError("Nieprawidłowy nagłówek USBPcap")
    size = min(declared,len(data)-offset)
    incoming = bool(data[21]&128)
    if data[22] == 2 and offset>27 and data[27]==0:
        incoming = False  # control SETUP always originates at the host
    return (size,0) if incoming else (0,size)


def _counters():
    return dict(packets=0, rx=0, tx=0, truncated=0, errors=0)


def usb_summary(path, endpoint=None):
    """Count captured bytes and failed completion records by endpoint address."""
    totals = _counters()
    endpoints = {}
    pairs = {}
    totals["failed_completions"] = []
    first = previous = None
    totals["longest_gap"] = None
    totals["timestamp_regressions"] = 0
    for index, (data, short, timestamp) in enumerate(_records(path, (249,)), 1):
        if first is None:
            first = timestamp
        rx, tx = usb_counts(data)
        ep = data[21]
        if endpoint is not None and ep != endpoint:
            continue
        device = struct.unpack_from("<HH", data, 17)
        if previous is not None:
            prior_time, prior_record = previous
            gap = timestamp - prior_time
            if gap < 0:
                totals["timestamp_regressions"] += 1
            elif gap and (not totals["longest_gap"] or gap > totals["longest_gap"]["gap_us"]):
                totals["longest_gap"] = dict(start_record=prior_record, end_record=index, gap_us=gap)
        previous = timestamp, index
        pair = (device, ep)
        if pair not in pairs:
            if len(pairs) >= 4096:
                raise ValueError("Przekroczono limit 4096 par urządzenie–endpoint.")
            pairs[pair] = _counters()
        status = struct.unpack_from("<I", data, 10)[0]
        failed = bool(data[16] & 1 and status & 0x80000000)
        if failed and len(totals["failed_completions"]) < 256:
            totals["failed_completions"].append(dict(
                record=index, elapsed_us=timestamp - first, device=f"{device[0]}:{device[1]}",
                endpoint=f"0x{ep:02X}", status=f"0x{status:08X}"))
        if ep not in endpoints:
            endpoints[ep] = _counters()
        for row in (totals, endpoints[ep], pairs[pair]):
            row["packets"] += 1
            row["rx"] += rx
            row["tx"] += tx
            row["truncated"] += short
            row["errors"] += failed
    grouped = {}
    for ((bus, address), ep), row in sorted(pairs.items()):
        grouped.setdefault(f"{bus}:{address}", {})[f"0x{ep:02X}"] = row
    totals["by_device"] = grouped
    totals["devices"] = list(grouped)
    totals["endpoints"] = {f"0x{k:02X}": v for k, v in sorted(endpoints.items())}
    return totals


def analyze_usb(path, endpoint=None):
    stats = usb_summary(path, endpoint)
    return (f"{path.name} • {stats['packets']} rekordów • RX {stats['rx']} B • TX {stats['tx']} B"
            f" • skrócone {stats['truncated']} • błędy USB {stats['errors']} • EP {len(stats['endpoints'])}")


def usbcap(item, path, stop, report):
    import threading
    hub,address,label = item
    if item not in usbchoices():
        raise ValueError("Zmienione urządzenia USB. Odśwież listę.")
    args = [usbtool(),"-d",hub,"--devices",str(address),"--snaplen","1048576","-o","-"]
    finished = threading.Event()
    stopping = threading.Event()
    with path.with_suffix(".log").open("wb") as log, subprocess.Popen(
            args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=log,
            creationflags=subprocess.CREATE_NO_WINDOW) as p:
        def watchdog():
            limit = time.monotonic()+1800
            while not finished.wait(.1):
                if stop.is_set() or time.monotonic()>=limit:
                    stopping.set()
                    p.kill()
                    break
        watcher = threading.Thread(target=watchdog,daemon=True)
        watcher.start()
        try:
            header = p.stdout.read(24)
            if len(header)!=24 or header[:8]!=pcap_header(249)[:8] or struct.unpack_from("<I",header,20)[0]!=249:
                raise ValueError("Brak nagłówka USBPcap. Sprawdź uprawnienia i "+path.with_suffix(".log").name)
            with path.open("xb") as file:
                file.write(header)
                last = time.monotonic()
                rx = tx = packets = 0
                snaplen = struct.unpack_from('<I', header, 16)[0]
                report(f"USB REC • {hub} • adres {address}")
                while not stop.is_set() and file.tell()<1024**3:
                    block = p.stdout.read(16)
                    if len(block) != 16 and (stopping.is_set() or stop.is_set()):
                        break
                    if not block:
                        raise RuntimeError("USBPcap zakończył zapis. Sprawdź " + path.with_suffix(".log").name)
                    size, _ = _record_lengths(block, min(snaplen, 1048576))
                    data = p.stdout.read(size)
                    if len(data) != size:
                        if stopping.is_set() or stop.is_set():
                            break
                        raise ValueError("Przerwano odczyt danych USBPcap")
                    usbpacket(block,data,address)
                    r,t = usb_counts(data)
                    rx += r
                    tx += t
                    packets += 1
                    file.write(block)
                    file.write(data)
                    if time.monotonic()-last>1:
                        file.flush()
                        report(f"USB REC • {packets} rekordów • RX {rx} B • TX {tx} B • {file.tell()/1048576:.1f} MiB")
                        last = time.monotonic()
        finally:
            finished.set()
            watcher.join()
            if p.poll() is None:
                p.kill()
            p.wait()
    stats = usb_summary(path)
    if not stats["packets"]:
        raise ValueError("Pusty PCAP. Sprawdź adres i ruch USB.")
    path.with_suffix(".json").write_text(json.dumps(dict(hub=hub, address=address, label=label,
                                        **stats), indent=2), encoding="utf8")
    return (f"{path.name} • {packets} rekordów USB • RX {rx} B • TX {tx} B"
            f" • skrócone {stats['truncated']} • błędy USB {stats['errors']}")


def _check_counts(row, fields):
    if not isinstance(row, dict) or any(type(row.get(k)) is not int or row[k] < 0 for k in fields):
        raise ValueError("Niepoprawne liczniki")


def _compare_rows(actual, saved, fields, prefix=""):
    return [f"{prefix}{k} {actual[k]} / {saved[k]}" for k in fields if actual[k] != saved[k]]


def _device_key(value):
    if not isinstance(value, str):
        raise ValueError
    bus, address = map(int, value.split(":"))
    if value != f"{bus}:{address}" or not (0 <= bus <= 65535 and 0 <= address <= 65535):
        raise ValueError
    return value


def _endpoint_diff(actual, rows, prefix=""):
    if not isinstance(rows, dict) or len(rows) > 256:
        raise ValueError
    metrics = ("packets", "rx", "tx", "truncated", "errors")
    for ep, row in rows.items():
        if len(ep) != 4 or ep != f"0x{int(ep, 16):02X}":
            raise ValueError
        _check_counts(row, metrics)
    differences = []
    for ep in sorted(actual.keys() | rows.keys()):
        if ep not in rows:
            differences.append(f"{prefix}{ep} tylko w PCAP")
        elif ep not in actual:
            differences.append(f"{prefix}{ep} tylko w JSON")
        else:
            differences.extend(_compare_rows(actual[ep], rows[ep], metrics, prefix + ep + " "))
    return differences


def _timeline_diff(stats, saved):
    """Compare optional metadata, including 1.7.7 events without timestamps."""
    differences, checked = [], []
    if "timestamp_regressions" in saved:
        _check_counts(saved, ("timestamp_regressions",))
        differences.extend(_compare_rows(stats, saved, ("timestamp_regressions",)))
        checked.append("cofnięcia czasu")
    if "longest_gap" in saved:
        gap, actual = saved["longest_gap"], stats["longest_gap"]
        fields = ("start_record", "end_record", "gap_us")
        if gap is not None:
            _check_counts(gap, fields)
            if not 0 < gap["start_record"] < gap["end_record"] or not gap["gap_us"]:
                raise ValueError
        if gap is not None and actual is not None:
            differences.extend(_compare_rows(actual, gap, fields, "longest_gap "))
        elif gap is not actual:
            differences.append("longest_gap tylko w " + ("PCAP" if actual else "JSON"))
        checked.append("najdłuższa przerwa")
    if "failed_completions" in saved:
        events = saved["failed_completions"]
        actual = stats["failed_completions"]
        if not isinstance(events, list) or len(events) > 256:
            raise ValueError
        if len(events) != len(actual):
            differences.append(f"failed_completions {len(actual)} / {len(events)}")
        timed = "longest_gap" in saved or "timestamp_regressions" in saved or any(
            isinstance(event, dict) and "elapsed_us" in event for event in events)
        fields = ["record", "device", "endpoint", "status"]
        if timed:
            fields.append("elapsed_us")
        for i, event in enumerate(events):
            _check_counts(event, ("record",))
            if not event["record"] or (timed and type(event.get("elapsed_us")) is not int):
                raise ValueError
            _device_key(event.get("device"))
            for key, width in (("endpoint", 2), ("status", 8)):
                value = event.get(key)
                if (not isinstance(value, str) or len(value) != width + 2
                        or value != f"0x{int(value, 16):0{width}X}"):
                    raise ValueError
            if i < len(actual):
                differences.extend(_compare_rows(actual[i], event, fields, f"zdarzenie {i+1} "))
        checked.append(f"zdarzenia USB ({len(events)} z {stats['errors']})" +
                       (" z czasem" if timed and events else ""))
    return differences, checked


def _audit_usb(path):
    """Read PCAP once and compare counters with an optional legacy or current sidecar."""
    stats = usb_summary(path)
    report = path.with_suffix(".json")
    try:
        with report.open("rb") as stream:
            raw = stream.read(2097153)
        if len(raw) > 2097152:
            raise ValueError
        saved = json.loads(raw.decode("utf-8-sig"))
        if not isinstance(saved, dict):
            raise ValueError
        fields = ["packets", "rx", "tx", "truncated"]
        if "errors" in saved:
            fields.append("errors")
        _check_counts(saved, fields)
        differences = _compare_rows(stats, saved, fields)
        if "address" in saved:
            address = saved["address"]
            if type(address) is not int or not 0 <= address <= 65535:
                raise ValueError
            observed = stats["devices"]
            if len(observed) != 1 or observed[0].split(":")[1] != str(address):
                actual_address = ", ".join(observed[:8]) or "brak"
                differences.append(f"adres USB (magistrala:adres) {actual_address} / {address}")
        scope = "Liczniki zbiorcze"
        if "devices" in saved:
            devices = saved["devices"]
            if not isinstance(devices, list) or len(devices) > 4096:
                raise ValueError
            keys = {_device_key(d) for d in devices}
            if len(keys) != len(devices):
                raise ValueError
            observed = set(stats["devices"])
            differences.extend(f"{d} tylko w JSON" for d in sorted(keys - observed))
            differences.extend(f"{d} tylko w PCAP" for d in sorted(observed - keys))
        if "endpoints" in saved:
            differences.extend(_endpoint_diff(stats["endpoints"], saved["endpoints"]))
            scope = "Liczniki zbiorcze i endpointy"
        if "by_device" in saved:
            groups = saved["by_device"]
            if not isinstance(groups, dict) or len(groups) > 4096:
                raise ValueError
            current = stats["by_device"]
            for d in sorted(current.keys() | groups.keys()):
                _device_key(d)
                if d in groups and not groups[d]:
                    raise ValueError
                differences.extend(_endpoint_diff(current.get(d, {}), groups.get(d, {}), d + " "))
            scope += " według urządzeń"
        timeline, checked = _timeline_diff(stats, saved)
        differences.extend(timeline)
        if checked:
            scope += ", " + ", ".join(checked)
    except FileNotFoundError:
        return stats, "Brak raportu JSON obok nagrania."
    except (ValueError, RecursionError):
        return stats, "Niepoprawny raport JSON. Sprawdź liczniki, adresy i dane zdarzeń."
    except OSError:
        return stats, "Nie udało się odczytać raportu JSON."
    if differences:
        return stats, "Różnice (PCAP / JSON) • " + " • ".join(differences)
    return stats, f"{scope} PCAP i JSON zgodne."


def audit_usb(path):
    stats, message = _audit_usb(path)
    if len(stats["devices"]) > 1:
        message = "Uwaga, sumy z wielu adresów USB • " + message
    if not stats["packets"]:
        message = "Puste nagranie USB • " + message
    return stats, message


def export_usb(path, stats, comparison):
    """Export the computed summary to a new file without re-reading the capture."""
    ext = path.suffix.lower()
    if ext == ".json":
        with path.open("x", encoding="utf8") as stream:
            json.dump(dict(stats, comparison=comparison[:4096]), stream, ensure_ascii=False, separators=(",", ":"))
    elif ext == ".csv":
        import csv
        fields = ("packets", "rx", "tx", "truncated", "errors")
        with path.open("x", encoding="utf-8-sig", newline="") as stream:
            writer = csv.writer(stream, delimiter=";")
            writer.writerow(["endpoint", *fields, "bus", "address"])
            writer.writerow(["TOTAL", *(stats[k] for k in fields), "", ""])
            for device, rows in stats.get("by_device", {":": stats["endpoints"]}).items():
                bus, address = device.split(":")
                for ep, row in rows.items():
                    writer.writerow([ep, *(row[k] for k in fields), bus, address])
    else:
        raise ValueError("Wybierz rozszerzenie .json lub .csv.")
