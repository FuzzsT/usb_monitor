import hashlib
import json
import os
import subprocess
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox

HELPER = Path(__file__).with_name("device.exe")


CLASS_NAMES = {
    "printer":"Drukarki", "printqueue":"Kolejki wydruku", "dot4print":"Drukarki DOT4",
    "system":"Urządzenia systemowe", "usb":"Kontrolery uniwersalnej magistrali szeregowej",
    "usbdevice":"Urządzenia USB", "monitor":"Monitory", "display":"Karty graficzne",
    "softwarecomponent":"Składniki oprogramowania", "firmware":"Oprogramowanie układowe",
    "softwaredevice":"Urządzenia programowe", "biometric":"Urządzenia biometryczne",
    "mtd":"Urządzenia technologii pamięci", "memorytechnologydriver":"Urządzenia technologii pamięci",
    "securitydevices":"Urządzenia zabezpieczeń", "securitydevice":"Urządzenia zabezpieczeń",
    "scsiadapter":"Kontrolery magazynu", "hdc":"Kontrolery IDE ATA/ATAPI",
    "fdc":"Kontrolery stacji dyskietek", "floppydisk":"Stacje dyskietek",
    "diskdrive":"Stacje dysków", "volume":"Woluminy", "volumesnapshot":"Migawki woluminów",
    "unknown":"Inne urządzenia", "":"Inne urządzenia", "net":"Karty sieciowe",
    "wpd":"Urządzenia przenośne", "ports":"Porty COM i LPT", "camera":"Kamery",
    "smartcardreader":"Czytniki kart inteligentnych", "hidclass":"Urządzenia HID",
    "bluetooth":"Bluetooth", "keyboard":"Klawiatury", "mouse":"Myszy",
    "image":"Urządzenia do obrazowania", "sdhost":"Kontrolery hosta SD",
    "storagevolume":"Woluminy magazynu", "ucm":"Menedżery złączy USB"
}


def group(d):
    cls = str(d.get("category") or "")
    return CLASS_NAMES.get(cls.casefold(), d.get("class_label") or cls)


def matches(d, selected, query, errors):
    if selected and group(d) != selected:
        return False
    if errors and d.get("status")=="OK" and group(d)!="Inne urządzenia":
        return False
    return not query or query.casefold() in " ".join(
        [group(d),detect(d),*(str(value) for value in d.values())]).casefold()


def detect(d):
    instance = d["id"].upper()
    bus = instance.split("\\")[0]
    cls = str(d.get("category") or "")
    text = " ".join(str(d.get(k) or "") for k in ("name","service","category","inf")).lower()
    if bus == "USB" and cls.casefold() in ("", "unknown", "usbdevice"):
        ids = str(d.get("compatible_ids") or "").upper()
        if "USB\\CLASS_FF" in ids.split(";") or any(x.startswith("USB\\CLASS_FF&") for x in ids.split(";")):
            return "USB / Vendor Specific"
    if cls.casefold() in CLASS_NAMES and cls.casefold() not in ("biometric","securitydevices","securitydevice","scsiadapter","hdc","ports","wpd","camera","image","hidclass","smartcardreader","bluetooth","usbdevice","usb",""):
        return cls
    if "controlvault" in text or "cvault" in text:
        kind = "ControlVault"
    elif "smartcardreader" in text or "smart card reader" in text:
        kind = "SmartCardReader"
    elif "ahci" in text and cls.lower() in ("hdc","scsiadapter"):
        kind = "AHCI"
    elif "mtp" in text:
        kind = "MTP"
    elif cls == "WPD" or instance.startswith("SWD\\WPDBUSENUM"):
        kind = "WPD"
    elif cls in ("Camera","Image") and ("usbvideo" in text or cls=="Camera"):
        kind = "Camera"
    elif cls == "HIDClass" or bus=="HID":
        kind = "HID"
    elif cls == "Bluetooth" or bus.startswith("BTH"):
        kind = "Bluetooth"
    elif d.get("port","").upper().startswith(("COM","LPT")):
        kind = d["port"][:3].upper()
    else:
        kind = cls or bus
    if bus.startswith("BTH"):
        bus = "Bluetooth"
    return kind if bus.lower()==kind.lower() else bus+" / "+kind


def start_node(device):
    title = str(device.get("name") or device["id"])
    key = hashlib.sha256(device["id"].encode()).hexdigest()[:32]
    p = subprocess.Popen([str(HELPER),"node",key,title],stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         creationflags=subprocess.CREATE_NO_WINDOW)
    if p.stdout.readline().strip()!=b"READY":
        error = p.communicate()[1].decode("ascii","replace")
        raise RuntimeError("Nie utworzono wpisu SWD. Wymagane uprawnienia administratora. "+error)
    return p


def copy_files(folder):
    folder.mkdir(parents=True)
    p = subprocess.run([str(HELPER),"import",str(folder)], capture_output=True,
                       creationflags=subprocess.CREATE_NO_WINDOW)
    files = [f for f in folder.rglob("*") if f.is_file()]
    if not files and not any(folder.iterdir()):
        folder.rmdir()
    if p.returncode or not files:
        raise RuntimeError(f"Anulowano lub nie ukończono importu. Pliki na dysku: {len(files)}. " +
                           p.stderr.decode("ascii","replace"))
    return f"Skopiowano {len(files)} plików • {sum(f.stat().st_size for f in files)} B • {folder.name}"


class Profiles:
    def __init__(self, app, book, root):
        self.app, self.root, self.book = app, root, book
        self.folder = root / "MTP"
        self.folder.mkdir(exist_ok=True)
        self.node = None
        self.pending = self.importing = False
        self.page = page = ttk.Frame(book,padding=10)
        book.add(page,text="   Profile Windows • MTP   ")
        bar = ttk.Frame(page)
        bar.pack(fill="x")
        for label, fn in [("Odśwież",self.refresh),("Podłącz profil SWD",self.attach),
                          ("Odłącz SWD",self.detach),("Import plików MTP",self.copy),
                          ("Pliki offline",lambda:os.startfile(self.folder))]:
            ttk.Button(bar,text=label,command=fn).pack(side="left",padx=3)
        ttk.Label(page, text="Zapisz profil w zakładce Urządzenia. SWD tworzy wpis programowy z nazwą źródła, bez funkcji sprzętowych.").pack(anchor="w",pady=6)
        self.state = tk.StringVar(value="Brak aktywnego profilu SWD")
        ttk.Label(page,textvariable=self.state,wraplength=790).pack(anchor="w")
        self.items = tk.Listbox(page,exportselection=False,height=7)
        self.items.pack(fill="both",expand=True,pady=4)
        self.refresh()

    def refresh(self):
        self.records = []
        self.items.delete(0,"end")
        for path in sorted(self.root.glob("20*.json"),reverse=True):
            try:
                d = json.loads(path.read_text(encoding="utf8"))
                self.items.insert("end",f"{path.stem}   {detect(d)}   {d.get('name') or d['id']}    {d.get('port','')}")
                self.records.append(d)
            except (ValueError, KeyError, OSError, TypeError):
                continue
        if self.records:
            self.items.selection_set(0)

    def attach(self):
        if self.pending or self.node or not self.items.curselection():
            return self.app.note("Wybierz zapisany profil i odłącz poprzedni wpis SWD.")
        d = self.records[self.items.curselection()[0]]
        if self.app.devices is None or d["id"] in self.app.devices:
            return self.app.note("Poczekaj na skan i odłącz oryginalny sprzęt przed utworzeniem wpisu.")
        if not messagebox.askyesno("Profil programowy",f"{d.get('name') or d['id']}\nUtworzyć tymczasowy wpis w Urządzeniach programowych Windows? Nie instaluje sterownika sprzętu.",default="no"):
            return
        self.pending = True
        self.state.set("Oczekiwanie na Windows…")
        def ready(proc):
            self.node = proc
            self.source = d["id"]
            self.pending = False
            self.state.set("SWD • "+str(d.get("name") or self.source))
            self.check()
        def failed(error):
            self.pending = False
            self.state.set(error)
        self.app.worker(lambda:start_node(d),ready,failed)

    def check(self):
        if self.node:
            if self.node.poll() is not None or self.source in (self.app.devices or {}):
                self.detach()
            else:
                self.page.after(1000,self.check)

    def detach(self):
        if self.node:
            p, self.node = self.node, None
            if p.poll() is None:
                p.stdin.close()
            self.state.set("Odłączono SWD")

    def copy(self):
        if self.importing:
            return
        self.book.select(self.page)
        self.importing = True
        self.app.note("Odblokuj telefon, wybierz transfer plików i wskaż pliki w oknie Windows.")
        path = self.folder / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        def done(msg):
            self.importing = False
            self.app.note(msg)
        self.app.worker(lambda:copy_files(path),done,done)
