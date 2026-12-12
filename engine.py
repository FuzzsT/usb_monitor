import json
import re
import socket
import subprocess
import time
from datetime import datetime
from pathlib import Path


def stamp():
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


def scan():
    script = Path(__file__).with_name("scan.ps1").read_text(encoding="utf-8")
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
        capture_output=True, timeout=60, creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode:
        raise RuntimeError(result.stderr.decode("utf8", "replace")[:500])
    rows = json.loads(result.stdout.decode("utf-8-sig"))
    return {d["id"]: d for d in rows}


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


class Recording:
    def __init__(self, path, device, baud=None):
        self.file = path.open("x", encoding="utf8", buffering=1)
        self.start = time.monotonic()
        self.key = device["id"]
        self.baud = baud
        self.total = 0
        self.write("start", device=device, baud=baud)

    def write(self, event, **info):
        row = dict(event=event, at=stamp(), ms=int((time.monotonic()-self.start)*1000), **info)
        self.file.write(json.dumps(row, ensure_ascii=False) + "\n")

    def receive(self, data):
        self.write("rx", hex=data.hex())
        self.total += len(data)

    def close(self):
        try:
            self.write("stop", size=self.total)
        finally:
            self.file.close()


def rows(path):
    with path.open(encoding="utf8") as file:
        for line in file:
            item = json.loads(line)
            if not isinstance(item, dict) or not isinstance(item.get("ms"), int) or item["ms"] < 0:
                raise ValueError("Niepoprawny czas zdarzenia")
            yield item


def replay(path, stop, report, tcp=False):
    with socket.socket() as server:
        client = None
        if tcp:
            server.bind(("127.0.0.1", 0))
            server.listen(1)
            server.settimeout(.3)
            report(f"Połącz klienta TCP z 127.0.0.1:{server.getsockname()[1]}")
            while not stop.is_set():
                try:
                    client, _ = server.accept()
                    client.settimeout(3)
                    break
                except socket.timeout:
                    continue
        try:
            start = time.monotonic()
            for item in rows(path):
                delay = item["ms"]/1000 - (time.monotonic()-start)
                if stop.wait(max(0, delay)):
                    return
                if item["event"] == "rx":
                    data = bytes.fromhex(item["hex"])
                    if client:
                        client.sendall(data)
                    report(f"RX {len(data)} B  {data[:24].hex(' ')}")
                else:
                    report(item["event"] + "  " + str(item.get("device", {}).get("name") or ""))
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
