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


def verify(path):
    count = truncated = 0
    with path.open("rb") as file:
        header = file.read(24)
        if len(header)!=24 or header[:8]!=pcap_header(1)[:8] or struct.unpack_from("<I",header,20)[0] not in (1,249):
            raise ValueError("Niepoprawny nagłówek PCAP")
        while block := file.read(16):
            if len(block)!=16:
                raise ValueError("Niepełny nagłówek pakietu")
            sec, usec, size, original = struct.unpack("<IIII", block)
            if usec >= 1000000 or size>16777216 or size>original or len(file.read(size))!=size:
                raise ValueError("Niepełny lub błędny pakiet")
            count += 1
            truncated += size < original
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


def analyze_usb(path):
    rx = tx = packets = 0
    with path.open("rb") as f:
        header = f.read(24)
        if len(header)!=24 or header[:8]!=pcap_header(249)[:8] or struct.unpack_from("<I",header,20)[0]!=249:
            raise ValueError("Wybierz klasyczny PCAP USBPcap, typ 249.")
        while block := f.read(16):
            if len(block)!=16:
                raise ValueError("Niepełny rekord")
            sec, usec, size, original = struct.unpack("<IIII", block)
            if usec >= 1000000 or size > 16777216 or size > original:
                raise ValueError("Niepoprawne metadane rekordu PCAP")
            data = f.read(size)
            if len(data)!=size:
                raise ValueError("Ucięty rekord")
            r,t = usb_counts(data)
            rx += r
            tx += t
            packets += 1
    return f"{path.name} • {packets} rekordów • RX {rx} B • TX {tx} B"


def usbcap(item, path, stop, report):
    import threading
    hub,address,label = item
    if item not in usbchoices():
        raise ValueError("Zmienione urządzenia USB. Odśwież listę.")
    args = [usbtool(),"-d",hub,"--devices",str(address),"--snaplen","1048576","-o","-"]
    finished = threading.Event()
    with path.with_suffix(".log").open("wb") as log, subprocess.Popen(
            args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=log,
            creationflags=subprocess.CREATE_NO_WINDOW) as p:
        def watchdog():
            limit = time.monotonic()+1800
            while not finished.wait(.1):
                if stop.is_set() or time.monotonic()>=limit:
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
                rx = tx = 0
                report(f"USB REC • {hub} • adres {address}")
                while not stop.is_set() and file.tell()<1024**3:
                    block = p.stdout.read(16)
                    if len(block)!=16:
                        break
                    size = struct.unpack_from("<I",block,8)[0]
                    if size>1048576:
                        raise ValueError("Zbyt duży rekord USB")
                    data = p.stdout.read(size)
                    if len(data)!=size:
                        break
                    usbpacket(block,data,address)
                    r,t = usb_counts(data)
                    rx += r
                    tx += t
                    file.write(block)
                    file.write(data)
                    if time.monotonic()-last>1:
                        file.flush()
                        report(f"USB REC • RX {rx} B • TX {tx} B • {file.tell()/1048576:.1f} MiB")
                        last = time.monotonic()
        finally:
            finished.set()
            watcher.join()
            if p.poll() is None:
                p.kill()
            p.wait()
    count, short = verify(path)
    path.with_suffix(".json").write_text(json.dumps(dict(hub=hub,address=address,label=label,rx=rx,tx=tx,
                                        packets=count,truncated=short),indent=2),encoding="utf8")
    if not count:
        raise ValueError("Pusty PCAP. Sprawdź adres i ruch USB.")
    return f"{path.name} • {count} rekordów USB • RX {rx} B • TX {tx} B • skrócone {short}"
