import json
import autocom
import diagnostics
import identity
import network
from loopback_ui import LoopbackWindow
from video import Video
from profiles import Profiles, detect, group, matches
from drives import Drives
from panel import Panel, read, save
import os
import queue
import re
import threading
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import ttk, messagebox, simpledialog, filedialog
import shutil

from engine import compatible, parse_uart, Recording, command_bytes, inspect_session, backup, export_rx, changes, replay, scan, stamp

DATA = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "USB_Monitor"
SESSIONS = DATA / "sessions"


def filename():
    return datetime.now().strftime("%Y%m%d-%H%M%S-%f")


def local_date(value):
    if not value:
        return "—"
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone().strftime("%d.%m.%Y %H:%M:%S")


class App:
    def __init__(self, root, test=False):
        self.root = root
        root.title("USB Monitor 1.7   /   Windows")
        root.geometry("1160x780")
        root.minsize(920, 660)
        SESSIONS.mkdir(parents=True, exist_ok=True)
        self.devices = None
        self.nics = []
        self.mac_busy = False
        self.probing = None
        self.retry_job = None
        self.rec = self.port = self.play = None
        self.messages = queue.Queue()
        self.latest = tk.StringVar(value="Szukam urządzeń Windows…")
        self.state = tk.StringVar(value="Gotowy")
        self.health = tk.StringVar()
        self.detail = tk.StringVar()
        self.follow = tk.BooleanVar(value=False)
        self.order = read(DATA / "order.json")
        self.pinned = None
        self.loopback = None
        self.capture = tk.BooleanVar()
        ttk.Style().configure("Treeview", rowheight=27)
        tk.Label(root, textvariable=self.latest, bg="#10243a", fg="#74e4c4",
                 font=("Segoe UI", 14, "bold"), anchor="w", padx=16, pady=14).pack(fill="x")
        top = ttk.Frame(root, padding=10)
        top.pack(fill="x")
        top.columnconfigure(0, weight=1)
        ttk.Label(top, textvariable=self.state, font=("Segoe UI", 10, "bold"),
                  wraplength=390).grid(row=0, column=0, sticky="w", padx=(0, 8))
        for col, (label, action) in enumerate((
                ("Diagnostyka localhost", self.open_loopback),
                ("FIDO • Hello • Digi", lambda: diagnostics.show(self)),
                ("Folder danych", lambda: os.startfile(DATA))), start=1):
            top.columnconfigure(col, uniform="top-actions")
            button = ttk.Button(top, text=label, command=action)
            button.grid(row=0, column=col, sticky="ew", padx=2, ipady=3)
            if col == 1:
                self.localhost_button = button
        ttk.Label(root, textvariable=self.health, padding=(12, 0)).pack(fill="x")
        association = ttk.Frame(root)
        association.pack(fill="x", padx=12)
        self.player_target = tk.StringVar()
        ttk.Label(association, text="Aplikacja do odtwarzania nowych nagrań").pack(side="left")
        ttk.Entry(association, textvariable=self.player_target, width=28).pack(side="left", padx=6)

        def select_target():
            name = filedialog.askopenfilename(filetypes=[("Program", "*.exe")])
            if name:
                self.player_target.set(Path(name).name)
        ttk.Button(association, text="Wybierz EXE…", command=select_target).pack(side="left")
        ttk.Button(association, text="Wyczyść", command=lambda: self.player_target.set("")).pack(side="left")
        book = ttk.Notebook(root)
        book.pack(fill="both", expand=True, padx=10, pady=8)
        live, library = ttk.Frame(book, padding=10), ttk.Frame(book, padding=10)
        book.add(live, text="   Urządzenia   ")
        book.add(library, text="   Biblioteka emulacji   ")
        bar = ttk.Frame(live)
        bar.pack(fill="x", pady=(0, 8))
        for col, (title, action) in enumerate([
                ("Backup driver", self.export_driver), ("Zapisz profil", self.profile),
                ("Auto COM", self.auto_com), ("●  Record", self.record), ("■  Stop", self.stop)]):
            bar.columnconfigure(col, weight=1, uniform="device-actions")
            ttk.Button(bar, text=title, command=action).grid(row=0, column=col, sticky="ew", padx=2, ipady=3)
        ttk.Checkbutton(bar, text="COM • RX/TX", variable=self.capture).grid(row=1, column=0, columnspan=2, sticky="w", pady=(5, 0))
        ttk.Checkbutton(bar, text="Śledź ostatnie", variable=self.follow).grid(row=1, column=3, columnspan=2, sticky="e", pady=(5, 0))
        serial_bar = ttk.Frame(live)
        serial_bar.pack(fill="x", pady=(0,8))
        ttk.Label(serial_bar, text="Polecenie COM").pack(side="left")
        self.format = ttk.Combobox(serial_bar, values=("HEX","UTF-8","UTF-8 + CRLF"), state="readonly", width=14)
        self.format.current(0)
        self.format.pack(side="left", padx=6)
        self.command = ttk.Entry(serial_bar)
        self.command.pack(side="left", fill="x", expand=True)
        ttk.Button(serial_bar, text="Wyślij TX…", command=self.send).pack(side="left", padx=5)
        filters = ttk.Frame(live)
        filters.pack(fill="x",pady=(0,5))
        filters.columnconfigure(0, weight=1)
        filters.columnconfigure(1, weight=1)
        self.classes = ttk.Combobox(filters,state="readonly",width=26,values=["Wszystkie klasy"])
        self.classes.current(0)
        self.classes.grid(row=0, column=0, sticky="ew", padx=(0, 3))
        self.classes.bind("<<ComboboxSelected>>",lambda _:self.render())
        self.query = tk.StringVar()
        self.bus_filter=ttk.Combobox(filters,state="readonly",width=18,values=["Wszystkie typy","USB","USB CD/DVD","Hub USB","Czytnik kart","Wirtualne","AnywhereUSB","FIDO HID","Z adresem MAC"])
        self.bus_filter.current(0)
        self.bus_filter.grid(row=0, column=1, sticky="ew", padx=3)
        self.bus_filter.bind("<<ComboboxSelected>>",lambda _:self.render())
        self.issues = tk.BooleanVar()
        ttk.Checkbutton(filters,text="Błędy / bez klasy",variable=self.issues,command=self.render).grid(row=0, column=2, sticky="w", padx=4)
        ttk.Button(filters,text="Szczegóły", command=self.properties).grid(row=0, column=3, sticky="ew", padx=(4, 0))
        search = ttk.Frame(filters)
        search.grid(row=1, column=0, columnspan=4, sticky="ew", pady=(5, 0))
        search.columnconfigure(1, weight=1)
        ttk.Label(search,text="Szukaj").grid(row=0, column=0, padx=(0, 6))
        ttk.Entry(search,textvariable=self.query).grid(row=0, column=1, sticky="ew")
        self.query.trace_add("write",lambda *_:self.render())
        table_panel = ttk.Frame(live)
        table_panel.pack(fill="both", expand=True)
        table_panel.rowconfigure(0, weight=1)
        table_panel.columnconfigure(0, weight=1)
        self.tree = ttk.Treeview(table_panel, columns=("name","type","port","serial","mac","status","date"),
                                 show="headings", selectmode="browse", height=7)
        for key, label, width in zip(self.tree["columns"], ["Urządzenie","Klasa","Port","S/N USB","MAC","Stan","Podłączono"],
                                     [224, 212, 54, 100, 145, 60, 142]):
            self.tree.heading(key, text=label)
            self.tree.column(key, width=width, minwidth=45, stretch=key == "name")
        scroll = ttk.Scrollbar(table_panel, orient="vertical", command=self.tree.yview)
        horizontal = ttk.Scrollbar(table_panel, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=scroll.set, xscrollcommand=horizontal.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        horizontal.grid(row=1, column=0, sticky="ew")
        self.tree.bind("<<TreeviewSelect>>", self.details)
        self.tree.bind("<Double-1>",lambda _:self.properties())
        ttk.Label(live, textvariable=self.detail, wraplength=800, padding=6).pack(fill="x")
        actions = ttk.Frame(library)
        actions.pack(fill="x")
        for col, (label, fn) in enumerate([("Odśwież", self.refresh), ("Odtwórz", self.start_play),
                          ("Emuluj RX przez TCP", lambda: self.start_play(True)),
                          ("Stop", self.stop), ("Eksport JSONL", self.copy), ("Zapisz RX .bin", self.binary)]):
            actions.columnconfigure(col, weight=1, uniform="library-actions")
            ttk.Button(actions, text=label, command=fn).grid(row=0, column=col, sticky="ew", padx=2, ipady=3)
        more = ttk.Frame(library)
        more.pack(fill="x", pady=6)
        ttk.Button(more, text="Podgląd HEX / ASCII", command=self.preview).pack(side="left", padx=3)
        ttk.Button(more, text="Symulator poleceń TCP", command=lambda: self.start_play(True, True)).pack(side="left", padx=3)
        ttk.Label(more, text="Tempo ×").pack(side="left", padx=6)
        self.speed = ttk.Combobox(more, values=("0.25","0.5","1","2","4"), width=6, state="readonly")
        self.speed.current(2)
        self.speed.pack(side="left")
        ttk.Button(more, text="Symulator COM", command=self.com_play).pack(side="right")
        self.sessions = tk.Listbox(library, exportselection=False, font=("Consolas", 10))
        self.sessions.pack(fill="both", expand=True)
        self.sessions.bind("<Double-1>", lambda event: self.preview())
        self.video = Video(self, book, DATA / "video")
        self.panel = Panel(self, book, DATA)
        self.profiles = Profiles(self,book,DATA)
        self.drives = Drives(self,book,DATA)
        log_panel = ttk.LabelFrame(root, text="Dziennik zdarzeń", padding=4)
        log_panel.pack(fill="x", padx=10, pady=(0,10))
        log_panel.columnconfigure(0, weight=1)
        self.log = tk.Text(log_panel, height=5, bg="#10243a", fg="#dbebfa", state="disabled",
                           font=("Consolas", 10), wrap="word")
        log_scroll = ttk.Scrollbar(log_panel, orient="vertical", command=self.log.yview)
        self.log.configure(yscrollcommand=log_scroll.set)
        self.log.grid(row=0, column=0, sticky="ew")
        log_scroll.grid(row=0, column=1, sticky="ns")
        self.refresh()
        if not test:
            self.root.after(500,self.read_macs)
            self.poll()
            self.pump()
        root.protocol("WM_DELETE_WINDOW", self.quit)

    def open_loopback(self, storage_path=None):
        if self.loopback is not None and self.loopback.window.winfo_exists():
            self.loopback.window.lift()
            return
        self.loopback = LoopbackWindow(self.root, storage_path=storage_path)

    def note(self, text):
        self.log.config(state="normal")
        self.log.insert("end", datetime.now().strftime("%H:%M:%S  ") + str(text) + "\n")
        if int(self.log.index("end").split(".")[0]) > 500:
            self.log.delete("1.0", "51.0")
        self.log.see("end")
        self.log.config(state="disabled")

    def worker(self, fn, ok, fail):
        def run():
            try:
                value = fn()
            except Exception as exc:
                self.messages.put((fail, str(exc)))
            else:
                self.messages.put((ok, value))
        threading.Thread(target=run, daemon=True).start()

    def read_macs(self,periodic=True):
        if periodic:
            self.root.after(20000,self.read_macs)
        if self.mac_busy:
            return
        self.mac_busy=True
        def done(rows):
            self.mac_busy=False
            self.nics=rows
        def failed(reason):
            self.mac_busy=False
            self.note("Odczyt MAC • "+reason)
        self.worker(lambda:network.adapters(include_virtual=True),done,failed)

    def poll(self):
        self.worker(scan, self.update, self.scan_error)

    def scan_error(self, reason):
        self.health.set("Błąd odczytu Windows • ponawiam za 5 s")
        self.note(reason)
        self.root.after(5000, self.poll)

    def pump(self):
        try:
            for _ in range(50):
                if self.messages.empty():
                    break
                callback, value = self.messages.get_nowait()
                callback(value)
            if self.port and self.rec:
                try:
                    data = self.port.read(min(65536, self.port.in_waiting))
                except Exception as exc:
                    self.drop_port()
                    self.rec.write("port_error", error=str(exc))
                    self.state.set("REC • brak odczytu COM, czekam na ponowne podłączenie")
                    self.note(exc)
                    self.retry_com(0)
                else:
                    if data:
                        self.rec.receive(data)
                        self.note(f"RX {len(data)} B  {data[:24].hex(' ')}" + autocom.preview(data,self.rec.device.get("encoding")))
                        self.update_counts()
        except Exception as exc:
            self.note(exc)
            self.stop()
        finally:
            self.root.after(40, self.pump)

    def update_counts(self):
        self.state.set(f"REC • {self.port.port} • RX {self.rec.total} B • TX {self.rec.sent} B")

    def selected(self):
        ids = self.tree.selection()
        return (self.devices or {}).get(ids[0]) if ids else None

    def details(self, *_):
        d = self.selected()
        if d:
            self.pinned = d["id"]
        self.detail.set(f"{d['id']}  •  {d.get('connection','')}\nSterownik  {d['inf'] or '—'}    Wersja  {d['version'] or '—'}   •   ContainerId {d.get('container') or '—'}" if d else "Wybierz urządzenie")

    def properties(self):
        d = self.selected()
        if not d:
            return self.note("Wybierz urządzenie")
        win = tk.Toplevel(self.root)
        win.title(d["name"] or d["id"])
        view = tk.Text(win,width=94,height=24,wrap="word",font=("Consolas",10))
        view.pack(fill="both",expand=True)
        view.insert("end",group(d)+"  •  "+detect(d)+"\n\n"+json.dumps(d,ensure_ascii=False,indent=2))
        view.config(state="disabled")

    def render(self,target=None):
        current = self.devices or {}
        target = target or self.pinned
        selected = self.classes.get() if self.classes.current()!=0 else ""
        pos = self.tree.yview()
        self.tree.delete(*self.tree.get_children())
        tag=self.bus_filter.get()
        for d in sorted(current.values(),key=lambda d:self.order[d["id"]]):
            if tag!="Wszystkie typy" and not identity.has_tag(d,tag):
                continue
            if matches(d,selected,self.query.get().strip(),self.issues.get()):
                self.tree.insert("", "end", iid=d["id"], values=(d["name"] or d["id"],group(d),
                                 d["port"],d.get("serial") or "—",d.get("mac") or "—",d["status"],local_date(d["arrival"])))
        if pos:
            self.tree.yview_moveto(pos[0])
        if target and self.tree.exists(target):
            self.tree.selection_set(target)
            if self.follow.get() or self.pinned is None:
                self.tree.see(target)
        self.details()
        self.health.set(f"Widoczne {len(self.tree.get_children())} / {len(current)}   •   Ostatni odczyt {stamp()[11:19]}")

    def update(self, current):
        self.root.after(1200, self.poll)
        self.health.set(f"Widoczne {len(self.tree.get_children())} / {len(current)}   •   Ostatni odczyt {stamp()[11:19]}")
        identity.describe(current,self.nics)
        if current == self.devices:
            return
        prev = self.devices
        selected = self.selected()
        self.devices = current
        events = list(changes(prev, current)) if prev is not None else []
        ordered = sorted(current.values(), key=lambda d: d["arrival"], reverse=True)
        arrived = [d for e,d in events if e in ("connect","reconnect")]
        recent = arrived[-1] if arrived else (ordered[0] if ordered and ordered[0]["arrival"] else None)
        if prev is None or arrived:
            self.latest.set("Ostatnio podłączono   /   " + ((recent["name"] or recent["id"]) if recent else "brak daty"))
        target = selected["id"] if selected else self.pinned
        if recent and (prev is None or (arrived and self.follow.get())):
            target = recent["id"]
        new_keys = sorted(set(current)-self.order.keys())
        for key in new_keys:
            self.order[key] = len(self.order)
        if new_keys:
            save(DATA / "order.json",self.order)
        previous = self.classes.get()
        labels = ["Wszystkie klasy"] + sorted({group(d) for d in current.values()} | {previous})
        self.classes["values"] = labels
        self.classes.set(previous)
        self.render(target)
        if any(d.get("category")=="Net" and event!="change" for event,d in events):
            self.root.after(1400,lambda:self.read_macs(False))
        for event, d in events:
            self.note(f"{event}  {d['name']}  {d['id']}")
            if d.get("category") == "Net" and event in ("connect","reconnect","disconnect"):
                self.panel.replug(d["id"])
            if self.probing and self.probing[0]==d["id"] and event in ("disconnect","reconnect"):
                self.probing[1].set()
            if self.rec and self.rec.key == d["id"]:
                self.rec.write(event, device=d)
                if event == "disconnect":
                    self.cancel_retry()
                    self.drop_port()
                    self.state.set("REC • podłącz ponownie do tego samego gniazda")
                elif event in ("connect","reconnect"):
                    self.open_port(d)
                elif self.rec.baud and self.port and not compatible(self.rec.device,d):
                    self.drop_port()
                    self.state.set("Zmieniono parametry urządzenia • zatrzymano COM")
                elif self.rec.baud and not self.port and d["port"] and self.retry_job:
                    self.open_port(d)
            try:
                with (DATA / "history.jsonl").open("a", encoding="utf8") as file:
                    file.write(json.dumps(dict(at=stamp(), event=event, device=d)) + "\n")
            except OSError as exc:
                self.note(exc)

    def profile(self):
        if d := self.selected():
            path = DATA / (filename() + ".json")
            path.write_text(json.dumps(d, indent=2, ensure_ascii=False), encoding="utf8")
            self.profiles.refresh()
            self.note(path)

    def export_driver(self):
        if d := self.selected():
            self.note("Eksport " + str(d["inf"]))
            self.worker(lambda: backup(d, DATA / "drivers" / filename()), self.note,
                        lambda err: messagebox.showerror("Backup driver", err))

    def auto_com(self):
        d = self.selected()
        if self.rec or self.play or self.probing or self.drives.busy or self.video.busy:
            return self.note("Zatrzymaj poprzednią sesję.")
        if not d or not re.fullmatch("COM[0-9]+",d["port"]):
            return self.note("Zaznacz urządzenie z portem COM.")
        if "VID_1209&PID_4D69" in d["id"].upper() or "greaseweazle" in str(d.get("name")).lower():
            self.drives.book.select(self.drives.page)
            return self.drives.flux.find()
        if not messagebox.askyesno("Auto COM",f"{d['port']} • nasłuch przez około 14 s. Urządzenie musi samo nadawać tekst. Zmiana parametrów i otwieranie portu może zresetować sprzęt. Kontynuować?",default="no"):
            return
        if not compatible(d,(self.devices or {}).get(d["id"],{})):
            return self.note("Zmieniono urządzenie.")
        cancel=threading.Event()
        self.probing=(d["id"],cancel)
        def progress(mode):
            self.messages.put((self.state.set,"Auto COM • "+d["port"]+" • "+mode))
        def error(msg):
            self.probing=None
            self.state.set("Auto COM • zakończono")
            self.note(msg)
        def done(ranked):
            error("Auto COM • "+", ".join(f"{mode} / {enc} / {n} B / {score} pkt" for score,mode,enc,n in ranked[:4]))
            best, mode, encoding, n = ranked[0]
            current=(self.devices or {}).get(d["id"],{})
            if cancel.is_set() or not compatible(d,current):
                return self.note("Anulowano lub zmieniono urządzenie.")
            if not any(row[3] for row in ranked):
                return self.note("Auto COM: 0 B — brak danych podczas nasłuchu. Sprawdź port, sterownik i czy urządzenie nadaje.")
            if best<75 or n<12:
                return self.note("Auto COM: odebrano dane binarne lub niejednoznaczne. Użyj Record z parametrami producenta.")
            ambiguity = len(ranked)>1 and best-ranked[1][0]<6
            label = "Kilka ustawień daje podobny wynik." if ambiguity else "Wynik szacunkowy."
            if not messagebox.askyesno("Auto COM",f"{d['port']} • {mode} • {encoding} • {n} B\n{label}\nOtworzyć i rozpocząć nagrywanie?",default="no"):
                return
            if self.rec or self.play or self.video.busy or self.drives.busy or not compatible(d,(self.devices or {}).get(d["id"],{})):
                return self.note("Zmieniono stan urządzenia.")
            device=dict(d,uart=mode,encoding=encoding)
            settings=read(DATA/"uart.json")
            settings[d["id"]]=device
            save(DATA/"uart.json",settings)
            self.rec=Recording(SESSIONS/(filename()+".jsonl"),device,parse_uart(mode)["baudrate"])
            self.open_port(device)
        self.worker(lambda:autocom.probe(d["port"],cancel,progress),done,error)

    def record(self):
        if self.probing:
            return self.note("Poczekaj na zakończenie Auto COM.")
        d = self.selected()
        if not d or self.rec or self.play:
            return messagebox.showinfo("Record", "Wybierz urządzenie i zatrzymaj poprzednią sesję.")
        if self.video.busy:
            return self.note("Zatrzymaj sesję wideo.")
        if self.panel.active:
            return self.note("Zatrzymaj aktywną sesję PCAP przed rozpoczęciem kolejnego Record.")
        if detect(d).split(" / ")[-1] in ("MTP","WPD") and messagebox.askyesno("MTP", "Skopiować wybrane pliki telefonu do biblioteki offline? Opcja „Nie” zapisuje tylko zdarzenia PnP."):
            return self.profiles.copy()
        if str(d.get("category")).lower() in ("camera", "image") and messagebox.askyesno("Kamera", "Przejść do nagrywania obrazu? W zakładce Kamera kliknij Nagraj obraz. Wybierz Nie dla samych zdarzeń PnP."):
            return self.video.scan(d)
        baud = None
        use_com = self.capture.get() and bool(re.fullmatch(r"COM[0-9]+", d.get("port","")))
        if not use_com and re.fullmatch(r"COM[0-9]+", d["port"]):
            use_com = messagebox.askyesnocancel("COM", f"Otworzyć {d['port']} i rejestrować dane? Opcja Nie zapisze tylko zdarzenia.")
            if use_com is None:
                return
        if not use_com and d["id"].upper().startswith("USB\\") and not d.get("port") and detect(d).split(" / ")[-1] not in ("HID","ControlVault","SmartCardReader","Camera","Image","WPD","MTP","Biometric","SecurityDevices"):
            choose = messagebox.askyesnocancel("Źródło danych", "Przejść do USBPcap, żeby mierzyć RX/TX? Wybierz kontroler i adres, a następnie PCAP USB. Opcja Nie to tylko historia PnP.")
            if choose is None:
                return
            if choose:
                return self.panel.find_usb(d)
        if use_com:
            if self.drives.busy or "VID_1209&PID_4D69" in d["id"].upper() or "greaseweazle" in str(d.get("name")).lower():
                self.drives.book.select(self.drives.page)
                return self.drives.flux.find()
            if not re.fullmatch(r"COM[0-9]+", d["port"]):
                return messagebox.showwarning("RX", "Wybierz interfejs z numerem COM lub wyłącz RX.")
            settings = read(DATA / "uart.json")
            old = settings.get(d["id"],{})
            default = old.get("uart","115200 8N1") if compatible(old,d) else "115200 8N1"
            value = simpledialog.askstring("Parametry UART", "Bod i format, np. 115200 8N1. Otwarcie może zresetować sprzęt.", initialvalue=default)
            if value is None:
                return
            try:
                baud = parse_uart(value)["baudrate"]
            except ValueError as exc:
                return messagebox.showwarning("UART",str(exc))
        cycle = messagebox.askyesnocancel("Record", f"{d['name']}\nCzy chcesz odłączyć i podłączyć urządzenie?\n"
                                         "Tak — zaczekaj na komunikat przed podłączeniem.\nNie — nagrywaj od razu.")
        if cycle is None:
            return
        latest = self.devices.get(d["id"],{})
        if not compatible(d,latest) or d.get("arrival")!=latest.get("arrival"):
            return self.note("Urządzenie zmieniło stan. Wybierz je ponownie.")
        d = latest
        if baud:
            d = dict(d,uart=value.upper().strip())
            if old.get("uart")==d["uart"] and compatible(old,d):
                d["encoding"]=old.get("encoding")
            settings[d["id"]] = d
            save(DATA / "uart.json",settings)
        self.rec = Recording(SESSIONS / (filename()+".jsonl"), d, baud)
        self.remember_target(Path(self.rec.file.name))
        self.note("REC  " + d["id"])
        if cycle:
            self.state.set("REC • odłącz urządzenie po bezpiecznym wysunięciu i poczekaj")
        else:
            self.open_port(d)

    def remember_target(self, path, default=""):
        target = self.player_target.get().strip() or default
        if target:
            try:
                path.with_suffix(path.suffix + ".target.json").write_text(
                    json.dumps({"target": Path(target).name}), encoding="utf8")
            except OSError as exc:
                self.note("Nie zapisano aplikacji: " + str(exc))

    def cancel_retry(self):
        if self.retry_job:
            self.root.after_cancel(self.retry_job)
            self.retry_job=None

    def retry_com(self,attempt):
        self.cancel_retry()
        rec=self.rec
        delay=identity.retry_delay(attempt)
        if delay is None:
            self.state.set("COM niedostępny • sprawdź port i sterownik")
            return
        def retry():
            self.retry_job=None
            if rec is self.rec and not self.port:
                d=self.devices.get(rec.key)
                if d:
                    self.open_port(d,attempt+1)
        self.state.set(f"COM • czekam na sterownik • próba {attempt+1}/6")
        self.retry_job=self.root.after(delay,retry)

    def open_port(self, d, attempt=0):
        self.cancel_retry()
        self.drop_port()
        self.state.set("REC • zdarzenia • " + str(d["name"] or d["category"]))
        if self.rec.baud:
            try:
                import serial
                if d.get("status")!="OK" or not re.fullmatch(r"COM[0-9]+", d["port"]):
                    raise ValueError("Port COM nie jest gotowy")
                if not compatible(self.rec.device,d):
                    raise ValueError("Zmiana S/N, GUID lub numeru portu. Wybierz ponownie właściwe urządzenie.")
                self.port = serial.Serial(d["port"], **parse_uart(self.rec.device["uart"]), timeout=0, write_timeout=.5)
            except Exception as exc:
                self.state.set("REC • tylko zdarzenia, błąd COM")
                self.note(exc)
                self.rec.write("port_error", error=str(exc))
                if not any(self.rec.device.get(k) and d.get(k) and self.rec.device[k]!=d[k] for k in ("serial","container","class_guid","port","id")):
                    self.retry_com(attempt)
            else:
                self.state.set("REC • RX " + d["port"])
                self.rec.opened = True
                self.rec.write("port_open", port=d["port"])

    def send(self):
        port, rec = self.port, self.rec
        if not port or not rec:
            return self.note("Włącz COM i rozpocznij Record na wybranym porcie.")
        try:
            data = command_bytes(self.command.get(), self.format.get())
        except ValueError as exc:
            return messagebox.showwarning("TX", str(exc))
        if not messagebox.askyesno("Potwierdź transmisję", f"Wyślij {len(data)} B do {port.port}?\n{rec.key}\n"
                                   + data[:48].hex(" ") + (" …" if len(data)>48 else "")
                                   + "\nUżywaj tylko znanych poleceń swojego urządzenia.", default="no"):
            return
        if port is not self.port or rec is not self.rec:
            return self.note("Zmieniono port lub sesję. Anulowano TX.")
        try:
            pending = port.in_waiting
            if pending:
                rec.receive(port.read(pending))
            sent = port.write(data)
            if sent:
                rec.transmit(data[:sent])
            if sent != len(data):
                raise IOError(f"Niepełna transmisja TX ({sent} B)")
            self.update_counts()
            self.note(f"TX {sent} B  {data[:24].hex(' ')}")
        except Exception as exc:
            self.note(f"Błąd TX • {exc}. Sprawdź stan urządzenia.")
            try:
                rec.write("port_error", error=str(exc))
            finally:
                self.stop()

    def preview(self):
        if path := self.session():
            def show(result):
                summary, content, _ = result
                win = tk.Toplevel(self.root)
                win.title(path.name)
                win.geometry("920x500")
                ttk.Label(win, text=summary, padding=10).pack(anchor="w")
                view = tk.Text(win, wrap="none", font=("Consolas", 10), bg="#10243a", fg="#dbebfa")
                for axis, side, fill in [("vertical", "right", "y"), ("horizontal", "bottom", "x")]:
                    key = "y" if axis == "vertical" else "x"
                    bar = ttk.Scrollbar(win, orient=axis, command=getattr(view, key+"view"))
                    bar.pack(side=side, fill=fill)
                    view.configure(**{key+"scrollcommand": bar.set})
                view.pack(fill="both", expand=True)
                view.insert("end", content)
                view.config(state="disabled")
            self.worker(lambda: inspect_session(path), show, self.note)

    def drop_port(self):
        if self.port:
            port, self.port = self.port, None
            port.close()

    def stop(self):
        self.panel.stop()
        self.cancel_retry()
        if self.probing:
            self.probing[1].set()
        self.video.stop()
        if self.play:
            self.play.set()
        if self.rec:
            rec, self.rec = self.rec, None
            try:
                self.drop_port()
            finally:
                rec.close()
            self.refresh()
            if not rec.baud:
                self.state.set("Zapisano zdarzenia PnP • bez pomiaru transmisji")
            elif not rec.opened:
                self.state.set("Zapisano zdarzenia • port nie został otwarty")
            else:
                self.state.set(f"Zapisano COM • RX {rec.total} B • TX {rec.sent} B")
            self.note(rec.file.name)

    def refresh(self):
        self.sessions.delete(0, "end")
        self.paths = sorted(SESSIONS.glob("*.jsonl"), reverse=True)
        for path in self.paths:
            try:
                with path.open(encoding="utf8") as file:
                    head = json.loads(file.readline())
                mode = f"COM {head['baud']}" if head['baud'] else "PnP"
                self.sessions.insert("end", f"{path.stem}   {mode:12}   {head['device']['name']}")
            except Exception:
                self.sessions.insert("end", path.name + "  •  błąd nagłówka")
        if self.paths:
            self.sessions.selection_set(0)

    def session(self):
        idx = self.sessions.curselection()
        if idx and not self.rec and not self.play and not self.video.busy and not self.probing:
            return self.paths[idx[0]]
        self.note("Zatrzymaj sesję i wybierz nagranie.")

    def copy(self):
        if path := self.session():
            dest = filedialog.asksaveasfilename(initialfile=path.name, defaultextension=".jsonl")
            if dest:
                shutil.copyfile(path, dest)
                self.note(dest)

    def binary(self):
        if path := self.session():
            dest = filedialog.asksaveasfilename(initialfile=path.stem+".bin", defaultextension=".bin")
            if dest:
                self.worker(lambda: export_rx(path, Path(dest)), self.note, self.note)

    def com_play(self):
        port = simpledialog.askstring("com0com", "Podaj koniec wirtualnej pary dla symulatora, np. COM21. Program testowy otwiera drugi koniec, np. COM20.")
        if port and re.fullmatch("COM[0-9]+", port.strip().upper()):
            self.start_play(com=port.strip().upper())

    def start_play(self, tcp=False, interactive=False, com=None):
        if path := self.session():
            speed = float(self.speed.get())
            self.play = threading.Event()
            stop = self.play
            self.state.set("Odtwarzanie • " + path.stem)
            def report(msg):
                self.messages.put((self.note, msg))
            def done(error):
                self.play = None
                self.state.set("Błąd odtwarzania" if error else "Zakończono odtwarzanie")
                if error:
                    self.note(error)
            self.worker(lambda: replay(path, stop, report, tcp, interactive, speed, com), done, done)

    def quit(self):
        if self.probing:
            self.probing[1].set()
        if self.drives.busy and self.drives.signal:
            self.drives.cancel()
            self.root.after(200,self.quit)
            return
        if self.profiles.importing:
            return self.note("Zakończ lub anuluj kopiowanie w oknie Windows.")
        if self.profiles.pending:
            self.root.after(200,self.quit)
            return
        self.profiles.detach()
        if self.panel.active:
            self.panel.stop()
            self.root.after(200,self.quit)
            return
        self.stop()
        if self.video.busy:
            self.video.closing = True
            return
        if self.loopback is not None and self.loopback.window.winfo_exists():
            self.loopback.close()
        self.root.destroy()


if __name__ == "__main__":
    import sys
    if sys.argv[1:] == ["--test-inventory"]:
        try:
            import drives
            import engine
            hardware=engine.inventory()
            mapped={d["id"]:d for d in hardware}
            identity.describe(mapped,network.adapters(include_virtual=True))
            if not diagnostics.report(mapped,None) or not hardware or not drives.EXE.is_file():
                raise RuntimeError("Brak modułu C lub pusty skan")
            drives.drives()
            drives.printers()
            import flux
            flux.selftest()
        except Exception:
            import traceback
            DATA.mkdir(parents=True, exist_ok=True)
            (DATA / "inventory-test-error.txt").write_text(traceback.format_exc(),encoding="utf8")
            sys.exit(1)
        sys.exit(0)
    if sys.argv[1:] == ["--test-localhost"]:
        try:
            import tempfile
            import time
            with tempfile.TemporaryDirectory() as directory:
                DATA = Path(directory)
                SESSIONS = DATA / "sessions"
                root = tk.Tk()
                app = App(root, test=True)
                root.geometry("920x740")
                root.update()
                # Verify the integrated button and the horizontally scrollable device grid.
                assert app.localhost_button.winfo_width() >= 100
                assert app.localhost_button.winfo_rootx() + app.localhost_button.winfo_width() <= root.winfo_rootx() + root.winfo_width()
                assert app.tree.cget("xscrollcommand")
                app.open_loopback(storage_path=DATA / "test-lab.sqlite3")
                root.update()
                assert len(app.loopback.tabs.tabs()) == 6
                deadline = time.monotonic() + 12
                while app.loopback.busy and time.monotonic() < deadline:
                    root.update()
                    time.sleep(.05)
                assert not app.loopback.busy
                ab = app.loopback.ab
                assert ab.b.instate(["disabled"])
                for slot in ("A", "B"):
                    assert app.loopback.refresh(slot)
                    assert not app.loopback.refresh(slot)
                    deadline = time.monotonic() + 12
                    while app.loopback.busy and time.monotonic() < deadline:
                        root.update()
                        time.sleep(.05)
                    assert not app.loopback.busy
                    assert ab.report()["baseline"] is not None
                assert ab.report()["complete"]
                assert ab.report()["after"] is not None
                assert len(ab.table["columns"]) == 7
                saved_ab = ab.report()
                ab.clear()
                ab.load_document(saved_ab)
                assert ab.report()["complete"] and ab.imported
                ab.view.set("Procesy")
                assert len(ab.table["columns"]) == 6
                ab.view.set("Porty lokalne")
                assert len(ab.table["columns"]) == 8
                ab.view.set("Szczegóły")
                assert len(ab.table["columns"]) == 7
                ab.clear()
                assert ab.report() is None
                assert ab.b.instate(["disabled"])
                observer = app.loopback.session
                observer.interval.set("1")
                assert observer.start()
                deadline = time.monotonic() + 18
                while (len(observer.model.samples) < 2 or app.loopback.busy) and time.monotonic() < deadline:
                    root.update()
                    time.sleep(.05)
                observer.marker_label.set('CI marker')
                assert observer.add_marker()
                observer.stop()
                assert len(observer.model.samples) >= 2
                assert all(row["status"] == "ok" for row in observer.model.samples)
                assert len(observer.timeline.get_children()) == len(observer.model.samples)
                assert not observer.report()["running"]
                assert observer.report()["markers"][0]["label"] == "CI marker"
                assert len(observer.marker_table.get_children()) == 1
                app.loopback.tabs.select(observer)
                observer.views.select(observer.graph_page)
                root.update()
                observer.metric.set("Zmiany")
                observer.render_graph()
                assert len(observer.canvas.find_all()) > 0
                observer.views.select(observer.marker_page)
                observer.marker_table.selection_set("1")
                observer.show_marker_sample()
                assert observer.views.select() == str(observer.timeline_page)
                observer.clear(confirm=False)
                assert observer.report() is None
                app.loopback.start_probe()
                deadline = time.monotonic() + 12
                while app.loopback.probe_busy and time.monotonic() < deadline:
                    root.update()
                    time.sleep(.05)
                assert not app.loopback.probe_busy and len(app.loopback.probes) == 4
                assert all(row["status"] == "pass" or
                           (row["family"] == "IPv6" and row["status"] == "unavailable")
                           for row in app.loopback.probes)
                lab = app.loopback.lab
                lab.delay.set("0")
                lab.start()
                assert lab.server.running
                lab.scenario()
                deadline = time.monotonic() + 12
                while lab.busy and time.monotonic() < deadline:
                    root.update()
                    time.sleep(.05)
                assert not lab.busy and lab.scenario_result["success"]
                assert len(lab.history.items) == 1
                app.quit()
                assert not lab.server.running
        except Exception:
            import traceback
            path = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "USB_Monitor"
            path.mkdir(parents=True, exist_ok=True)
            (path / "localhost-test-error.txt").write_text(traceback.format_exc(), encoding="utf8")
            sys.exit(1)
        sys.exit(0)
    if sys.argv[1:] == ["--test-video"]:
        try:
            from video import packaged_test
            packaged_test(tk.Tk())
        except Exception:
            import traceback
            DATA.mkdir(parents=True, exist_ok=True)
            (DATA / "video-test-error.txt").write_text(traceback.format_exc(), encoding="utf8")
            sys.exit(1)
        sys.exit(0)
    root = tk.Tk()
    App(root)
    root.mainloop()
