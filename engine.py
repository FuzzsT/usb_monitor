import json
import re
import socket
import subprocess
import time
import threading
from datetime import datetime
from pathlib import Path


def stamp():
    return datetime.now().astimezone().isoformat(timespec="milliseconds")





def assign_serials(devices, output):
    mapping = {}
    for line in output.splitlines():
        fields = line.split("\t")
        if len(fields) == 3:
            key, model, serial = fields
            mapping.setdefault((key.upper(), model.upper()), set()).add(serial)
    by_id = {key.upper(): value for key, value in devices.items()}
    for d in devices.values():
        d["serial"] = ""
        current = d
        for _ in range(5):
            if not current:
                break
            match = re.match(r"USB\\(VID_[0-9A-F]{4}&PID_[0-9A-F]{4})", current["id"].upper())
            if match:
                key = (current["driver_key"].upper(), match[1])
                values = mapping.get(key, set())
                if len(values) == 1:
                    d["serial"] = next(iter(values))
                    break
                if "&MI_" not in current["id"].upper().split("\\")[1]:
                    break
            current = by_id.get(current["parent"].upper())


FIELDS = ("id name category class_label class_guid container parent driver_key location "
          "service arrival inf version hardware_ids compatible_ids manufacturer enumerator port status").split()


def parse_inventory(output):
    rows = []
    for line in output.split("\n"):
        if not line:
            continue
        row = line.rstrip("\r").split("\t")
        if len(row) != len(FIELDS) or not row[0]:
            raise ValueError("Niepoprawna odpowiedź inventory.exe")
        rows.append(dict(zip(FIELDS,row)))
    if not rows:
        raise ValueError("Pusta lista PnP. Ponawiam odczyt.")
    return rows


def inventory():
    exe = Path(__file__).with_name("inventory.exe")
    if exe.is_file():
        result = subprocess.run([str(exe)],capture_output=True,timeout=45,
                                creationflags=subprocess.CREATE_NO_WINDOW)
        if result.returncode:
            raise OSError("SetupAPI: błąd skanowania " + str(result.returncode))
        return parse_inventory(result.stdout.decode("utf8"))
    script = Path(__file__).with_name("scan.ps1").read_text(encoding="utf-8")
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
        capture_output=True, timeout=60, creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode:
        raise RuntimeError(result.stderr.decode("utf8", "replace")[:500])
    return json.loads(result.stdout.decode("utf-8-sig"))


def read_serials():
    try:
        native = subprocess.run([str(Path(__file__).with_name("serials.exe"))],
                                capture_output=True, timeout=6, creationflags=subprocess.CREATE_NO_WINDOW)
        return native.stdout.decode("utf8", "replace")
    except (OSError, subprocess.TimeoutExpired):
        return ""


class SerialLookup:
    """Never delay PnP polling on an unresponsive USB hub."""
    def __init__(self):
        self.lock=threading.Lock()
        self.pending=False
        self.signature=()
        self.cache={}
        self.attempt=0
        self.next=0
        self.generation=0

    def complete(self,generation,rows):
        try:
            assign_serials(rows,read_serials())
            with self.lock:
                if generation==self.generation:
                    self.cache.update({key:d["serial"] for key,d in rows.items() if d["serial"]})
        finally:
            with self.lock:
                self.pending=False

    def fill(self,devices):
        sig=tuple(sorted((d["id"],d.get("arrival"),d.get("driver_key"),d.get("parent"))
                         for d in devices.values() if d["id"].upper().startswith(("USB\\","FTDIBUS\\"))))
        with self.lock:
            if sig!=self.signature:
                same={item[0] for item in set(sig)&set(self.signature)}
                self.cache={k:v for k,v in self.cache.items() if k in same}
                self.generation+=1
                self.signature=sig
                self.attempt=0
                self.next=0
            for key,d in devices.items():
                d["serial"]=self.cache.get(key,"")
            if sig and not self.pending and time.monotonic()>=self.next:
                self.attempt+=1
                self.next=time.monotonic()+{1:2,2:4,3:8}.get(self.attempt,60)
                self.pending=True
                rows={i:devices[i].copy() for i,*_ in sig}
                threading.Thread(target=self.complete,args=(self.generation,rows),daemon=True).start()


_lookup=SerialLookup()


def scan():
    devices = {d["id"]: d for d in inventory()}
    _lookup.fill(devices)
    return devices


def changes(old, new):
    for key in old.keys() - new.keys():
        yield "disconnect", old[key]
    for key, device in sorted(new.items(), key=lambda pair: pair[1]["arrival"]):
        before = old.get(key)
        if not before:
            yield "connect", device
        elif before["arrival"] and device["arrival"] and before["arrival"] != device["arrival"]:
            yield "reconnect", device
        elif before != device:
            yield "change", device


def backup(device, folder):
    inf = device.get("inf") or ""
    if not re.fullmatch(r"oem[0-9]+\.inf", inf, re.I):
        raise ValueError("Brak pakietu OEM do eksportu. Sterowniki systemowe są częścią Windows.")
    folder.mkdir(parents=True)
    (folder / "device.json").write_text(json.dumps(device, indent=2), encoding="utf8")
    proc = subprocess.run(["pnputil.exe", "/export-driver", inf, str(folder)],
                          capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW, timeout=180)
    (folder / "pnputil.log").write_bytes(proc.stdout + proc.stderr)
    if proc.returncode or not any(folder.rglob("*.inf")):
        raise RuntimeError(f"Eksport nieudany ({proc.returncode}). Sprawdź uprawnienia administratora i {folder}/pnputil.log")
    return str(folder)


def parse_uart(value):
    match = re.fullmatch(r"(\d{1,7})\s+([78])([NEO])([12])",value.strip().upper())
    if not match or not 1<=int(match[1])<=4000000:
        raise ValueError("Format UART np. 115200 8N1 lub 9600 7E2")
    return dict(baudrate=int(match[1]),bytesize=int(match[2]),parity=match[3],stopbits=int(match[4]))


def compatible(before, after):
    return all(not before.get(k) or before[k] == after.get(k)
               for k in ("id","serial","container","class_guid","port"))


class Recording:
    def __init__(self, path, device, baud=None):
        self.file = path.open("x", encoding="utf8", buffering=1)
        self.start = time.monotonic()
        self.device = device.copy()
        self.key = device["id"]
        self.baud = baud
        self.total = self.sent = 0
        self.opened = False
        self.write("start", device=device, baud=baud)

    def write(self, event, **info):
        row = dict(event=event, at=stamp(), ms=int((time.monotonic()-self.start)*1000), **info)
        self.file.write(json.dumps(row, ensure_ascii=False) + "\n")

    def transmit(self, data):
        self.write("tx", hex=data.hex())
        self.sent += len(data)

    def receive(self, data):
        self.write("rx", hex=data.hex())
        self.total += len(data)

    def close(self):
        try:
            self.write("stop", size=self.total, tx=self.sent)
        finally:
            self.file.close()


def rows(path):
    with path.open(encoding="utf8") as file:
        for line in file:
            item = json.loads(line)
            if not isinstance(item, dict) or not isinstance(item.get("ms"), int) or item["ms"] < 0:
                raise ValueError("Niepoprawny czas zdarzenia")
            yield item


def command_bytes(text, mode):
    if mode == "HEX":
        data = bytes.fromhex(text)
    elif mode in ("UTF-8", "UTF-8 + CRLF"):
        data = text.encode("utf8") + (b"\r\n" if mode.endswith("CRLF") else b"")
    else:
        raise ValueError("Nieznany format")
    if not 1 <= len(data) <= 1024:
        raise ValueError("Polecenie musi zawierać 1–1024 bajtów.")
    return data


def describe(item):
    event = item["event"]
    if event in ("tx", "rx"):
        data = bytes.fromhex(item["hex"])
        sample = data[:32]
        ascii_view = "".join(chr(b) if 32 <= b < 127 else "." for b in sample)
        return f"{event.upper()} {len(data)} B  {sample.hex(' ')}  |{ascii_view}|" + (" …" if len(data)>32 else "")
    return event + "  " + str(item.get("error") or item.get("device", {}).get("name") or item.get("port") or "")


def inspect_session(path, limit=500):
    preview = []
    sizes = {"tx": 0, "rx": 0}
    count = last = 0
    complete = opened = serial = False
    for item in rows(path):
        if item["ms"] < last:
            raise ValueError("Niespójna oś czasu")
        last = item["ms"]
        event = item["event"]
        if not count:
            if event != "start":
                raise ValueError("Brak początku nagrania")
            device = item["device"]["id"]
            serial = bool(item.get("baud"))
        if event == "port_open":
            opened = True
        if event in sizes:
            sizes[event] += len(bytes.fromhex(item["hex"]))
        if count < limit:
            preview.append(f"{last/1000:10.3f} s   {describe(item)}")
        count += 1
        complete = event == "stop"
    if not count:
        raise ValueError("Pusta sesja")
    if count > limit:
        preview.append(f"… Pominięto {count-limit} wpisów w podglądzie.")
    status = "zakończono" if complete else "brak końca sesji"
    traffic = f"RX {sizes['rx']} B   •   TX {sizes['tx']} B"
    if not any(sizes.values()) and not opened:
        traffic = "COM nie został otwarty" if serial else "PnP • wyłącznie zdarzenia"
    elif not any(sizes.values()):
        traffic = "COM otwarty • brak transmisji"
    summary = f"{device}\n{last/1000:.3f} s   •   {traffic}   •   {count} wpisów   •   {status}"
    return summary, "\n".join(preview), sizes


def expect_command(client, expected, stop, timeout=30):
    received = bytearray()
    deadline = time.monotonic() + timeout
    client.settimeout(.25)
    try:
        while len(received) < len(expected):
            if stop.is_set():
                return False
            if time.monotonic() >= deadline:
                raise TimeoutError("Przekroczono czas oczekiwania na polecenie TX.")
            try:
                part = client.recv(len(expected) - len(received))
            except socket.timeout:
                continue
            if not part:
                raise ConnectionError("Klient zakończył połączenie przed poleceniem.")
            received.extend(part)
            if not expected.startswith(received):
                raise ValueError("Polecenie inne niż w nagraniu. Symulacja zatrzymana.")
        return True
    finally:
        client.settimeout(3)


def virtual_ports():
    script = r"""
$ErrorActionPreference='Stop'
Get-PnpDevice -Class Ports -PresentOnly | Where-Object {
    $_.InstanceId -like 'COM0COM\*' -or $_.Service -eq 'com0com'
} | ForEach-Object {
    $k = "HKLM:\SYSTEM\CurrentControlSet\Enum\$($_.InstanceId)\Device Parameters"
    (Get-ItemProperty -LiteralPath $k -Name PortName -ErrorAction SilentlyContinue).PortName
}
"""
    result = subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-Command",script],
                            capture_output=True, timeout=20, creationflags=subprocess.CREATE_NO_WINDOW)
    return [s for s in result.stdout.decode("ascii","ignore").splitlines() if re.fullmatch("COM[0-9]+",s)]


class VirtualClient:
    def __init__(self, port, path):
        import serial
        if port not in virtual_ports():
            raise ValueError("Wymagany port z istniejącej pary com0com. Nie otwarto sprzętu.")
        with path.open(encoding="utf8") as file:
            head = json.loads(file.readline())
        settings = parse_uart(head["device"].get("uart") or f"{head['baud']} 8N1")
        self.io = serial.Serial(port, **settings, timeout=.25, write_timeout=2)

    def recv(self,n):
        data = self.io.read(n)
        if not data:
            raise socket.timeout()
        return data

    def sendall(self,data):
        if self.io.write(data) != len(data):
            raise IOError("Niepełny zapis COM")

    def settimeout(self,t):
        self.io.timeout = t

    def close(self):
        self.io.close()


def replay(path, stop, report, tcp=False, interactive=False, speed=1, com=None, connect_timeout=60):
    if speed not in (.25, .5, 1, 2, 4):
        raise ValueError("Niepoprawne tempo")
    if interactive:
        tcp = True
    if tcp or com:
        _, _, sizes = inspect_session(path, 0)
        if not sizes["rx"]:
            raise ValueError("Brak danych RX do wysłania.")
        if com:
            interactive = bool(sizes["tx"])
        if interactive and not sizes["tx"]:
            raise ValueError("Brak poleceń TX. Wybierz zwykłą emulację RX.")
    if stop.is_set():
        return
    if connect_timeout <= 0:
        raise ValueError("Niepoprawny timeout połączenia")
    with socket.socket() as server:
        client = None
        if com:
            client = VirtualClient(com, path)
            report(f"Symulator COM • {com}")
        elif tcp:
            server.bind(("127.0.0.1", 0))
            server.listen(1)
            server.settimeout(.3)
            report(f"Połącz klienta TCP z 127.0.0.1:{server.getsockname()[1]}")
            deadline = time.monotonic() + connect_timeout
            while not stop.is_set():
                if time.monotonic() >= deadline:
                    raise TimeoutError("Klient TCP nie połączył się w wymaganym czasie.")
                try:
                    client, _ = server.accept()
                    client.settimeout(3)
                    break
                except socket.timeout:
                    continue
            if client is None:
                return
        try:
            if tcp:
                report("Klient TCP połączony • inicjalizacja odtwarzania")
            start = time.monotonic()
            anchor = 0
            for item in rows(path):
                if stop.is_set():
                    return
                if interactive and item["event"] == "tx":
                    report("Czekam na " + describe(item))
                    if not expect_command(client, bytes.fromhex(item["hex"]), stop):
                        return
                    anchor = item["ms"]
                    start = time.monotonic()
                    report("Polecenie zgodne")
                    continue
                delay = (item["ms"] - anchor)/1000/speed - (time.monotonic()-start)
                if stop.wait(max(0, delay)):
                    return
                if client and item["event"] == "rx":
                    client.sendall(bytes.fromhex(item["hex"]))
                report(describe(item))
        finally:
            if client:
                client.close()

def export_rx(path, dest):
    if path.resolve() == dest.resolve() or dest.suffix.lower() != ".bin":
        raise ValueError("Wybierz osobny plik .bin")
    import tempfile
    import os
    with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as tmp:
        name = tmp.name
    try:
        with open(name, "wb") as file:
            for row in rows(path):
                if row["event"] == "rx":
                    file.write(bytes.fromhex(row["hex"]))
            if not file.tell():
                raise ValueError("Sesja nie zawiera danych RX")
        os.replace(name, dest)
    finally:
        Path(name).unlink(missing_ok=True)
    return str(dest)
