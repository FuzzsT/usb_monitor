import json
import os
import threading
import tkinter as tk
from datetime import datetime
from tkinter import ttk, messagebox, filedialog

import network
import screens


def save(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf8")
    tmp.replace(path)


def read(path):
    if path.exists():
        return json.loads(path.read_text(encoding="utf8"))
    return {}


class Panel:
    def __init__(self, app, book, root):
        self.app, self.root = app, root
        self.folder = root / "captures"
        self.folder.mkdir(exist_ok=True, parents=True)
        self.rules = root / "wifi.json"
        self.layout = root / "screens.json"
        self.nics, self.usb = [], []
        self.pending = self.active = False
        self.usb_pending = False
        self.seen = set()
        self.book = book
        self.page = page = ttk.Frame(book, padding=8)
        book.add(page, text="   Sieć • PCAP • Ekrany   ")
        self.status = tk.StringVar(value="Odśwież listę i wybierz interfejs do nagrania.")
        def row():
            frame = ttk.Frame(page)
            frame.pack(fill="x", pady=4)
            return frame
        def button(frame,title,command):
            ttk.Button(frame,text=title,command=command).pack(side="left",padx=3)
        def combo(frame):
            field = ttk.Combobox(frame,state="readonly")
            field.pack(side="left",fill="x",expand=True)
            return field
        bar = row()
        button(bar,"Karty sieciowe",self.scan)
        self.nic = combo(bar)
        self.nic.bind("<<ComboboxSelected>>",self.select)
        button(bar,"● PCAP sieci",lambda:self.start(False))
        self.info = ttk.Label(page, text="GUID karty")
        self.info.pack(anchor="w")
        wifi = row()
        ttk.Label(wifi,text="Profil Wi-Fi Windows").pack(side="left")
        self.profile = ttk.Entry(wifi,width=19)
        self.profile.pack(side="left",padx=4)
        ttk.Label(wifi,text="SSID").pack(side="left")
        self.ssid = ttk.Entry(wifi,width=19)
        self.ssid.pack(side="left",padx=4)
        button(wifi,"Zapisz i połącz przy podpięciu",self.bind_wifi)
        button(wifi,"Usuń regułę",self.forget)
        bar = row()
        button(bar,"Źródła USBPcap",self.find_usb)
        self.device = combo(bar)
        button(bar,"● PCAP USB",lambda:self.start(True))
        bar = row()
        button(bar,"■ Stop PCAP",self.stop)
        button(bar,"RX/TX pliku USB",self.analyze)
        button(bar,"Folder PCAP",lambda:os.startfile(self.folder))
        ttk.Label(bar,text="Limit sesji 30 min lub 1 GiB • tylko własne urządzenia").pack(side="left",padx=8)
        bar = row()
        button(bar,"Zapisz układ ekranów",self.save_layout)
        button(bar,"Przywróć układ",self.restore_layout)
        ttk.Label(bar,text="Pozycje i ekran główny • tryb Rozszerz").pack(side="left",padx=6)
        ttk.Label(page,textvariable=self.status,wraplength=790).pack(anchor="w")
        app.root.after(2000,self.timer)

    def notify(self,msg):
        self.status.set(msg)
        self.app.note(msg)

    def replug(self, instance):
        if self.rules.exists():
            for key,rule in read(self.rules).items():
                if rule["id"].upper()==instance.upper():
                    self.seen.discard(key)
                    if not self.active:
                        self.app.root.after(1500,self.scan)

    def timer(self):
        if self.rules.exists() and not self.active:
            self.scan()
        self.app.root.after(12000,self.timer)

    def scan(self):
        if self.pending:
            return
        self.pending = True
        def failed(error):
            self.pending = False
            self.notify(error)
        def done(items):
            self.pending = False
            old = self.selected()
            self.nics = items
            self.nic.set("")
            self.nic["values"] = [f"{a['name']} • {a['status']} • {a['mac']}" for a in items]
            rules = read(self.rules)
            present = set()
            for i,a in enumerate(items):
                if old and old["guid"] == a["guid"]:
                    self.nic.current(i)
                key = a["guid"]
                rule = rules.get(key)
                if rule and a["id"] and rule["id"]==a["id"] and a["status"] in ("Up","Disconnected"):
                    present.add(key)
                    if key not in self.seen and not self.active:
                        self.join(a,rule)
            if not self.active:
                self.seen = present
            if not self.selected():
                self.info.config(text="Wybierz kartę z listy" if items else "Brak kart fizycznych")
        self.app.worker(network.adapters,done,failed)

    def selected(self):
        i = self.nic.current()
        if 0 <= i < len(self.nics):
            return self.nics[i]

    def select(self,*_):
        a = self.selected()
        if not a:
            return
        self.info.config(text=f"GUID {a['guid']}   •   {a['id']}")
        rule = read(self.rules).get(a["guid"],{})
        for widget,key in [(self.profile,"profile"),(self.ssid,"ssid")]:
            widget.delete(0,"end")
            widget.insert(0,rule.get(key,""))

    def join(self,a,rule):
        self.app.worker(lambda:network.connect(a,rule["profile"],rule["ssid"]),self.notify,self.notify)

    def bind_wifi(self):
        a = self.selected()
        if self.active or not a or not a["id"] or a["media"] not in (1,9):
            return self.notify("Zatrzymaj PCAP i wybierz kartę Wi-Fi.")
        profile, ssid = self.profile.get(),self.ssid.get()
        if not profile or not 1<=len(ssid.encode())<=32:
            return self.notify("Podaj nazwę istniejącego profilu i SSID.")
        if not messagebox.askyesno("Wi-Fi",f"Połączyć {a['name']} z {ssid} teraz, przy starcie i po powrocie karty? Może to przerwać bieżące połączenie.",default="no"):
            return
        rules = read(self.rules)
        rules[a["guid"]] = rule = dict(profile=profile,ssid=ssid,id=a["id"])
        save(self.rules,rules)
        self.seen.add(a["guid"])
        self.join(a,rule)

    def forget(self):
        if a := self.selected():
            rules = read(self.rules)
            rules.pop(a["guid"],None)
            save(self.rules,rules)
            self.select()
            self.notify("Usunięto regułę aplikacji. Profil Windows pozostaje.")

    def analyze(self):
        from pathlib import Path
        name = filedialog.askopenfilename(initialdir=self.folder,filetypes=[("USBPcap","*.pcap *.cap")])
        if name:
            path = Path(name)
            def complete(result):
                stats, comparison = result
                self.notify(f"{path.name} • RX {stats['rx']} B • TX {stats['tx']} B • {comparison[:180]}")
                show_usb_stats(self.page, path.name, stats, comparison)
            self.app.worker(lambda: network.audit_usb(path), complete, self.notify)

    def find_usb(self, target=None):
        if self.usb_pending:
            return self.notify("Wyszukiwanie USBPcap już trwa.")
        if self.active:
            return self.notify("Zatrzymaj PCAP przed odświeżeniem źródeł.")
        self.book.select(self.page)
        self.device.set('')
        self.device['values'] = ()
        self.usb = []
        self.usb_pending = True
        target_name = str((target or {}).get('name') or (target or {}).get('id') or '')
        self.status.set('Wyszukiwanie adresów USBPcap…' + (' • ' + target_name if target_name else ''))
        def done(items):
            self.usb_pending = False
            self.usb = items
            self.device.set("")
            self.device["values"] = [f"{hub} • USB address {addr} • {name}" for hub,addr,name in items]
            self.status.set(("Wybierz i zweryfikuj adres sprzętu USB" if items else "Brak urządzeń USBPcap") + (" • cel: " + target_name if target_name else ""))
        def failed(error):
            self.usb_pending = False
            self.notify(error)
        self.app.worker(network.usbchoices,done,failed)

    def start(self,usb):
        if usb and self.usb_pending:
            return self.notify("Poczekaj na zakończenie wyszukiwania USBPcap.")
        if self.app.rec or self.app.play or self.app.probing or self.app.video.busy:
            return self.notify("Zatrzymaj poprzednią sesję Record, Replay, Auto COM lub Video.")
        if self.active:
            return self.notify("Trwa nagrywanie PCAP")
        if usb:
            idx = self.device.current()
            if not 0 <= idx < len(self.usb):
                return self.notify("Najpierw odśwież źródła USBPcap i wybierz urządzenie")
            item = self.usb[idx]
            name = str(item)
        else:
            item = self.selected()
            if not item:
                return self.notify("Wybierz kartę sieciową.")
            name = item["name"] + " • " + item["guid"]
        if not messagebox.askyesno("Zapis PCAP",f"{name}\nZapisać ruch lokalnie? Może zawierać dane prywatne. Nie przepinaj sprzętu podczas rejestracji.",default="no"):
            return
        self.active = True
        self.signal = threading.Event()
        path = self.folder / (("USB-" if usb else "NET-")+datetime.now().strftime("%Y%m%d-%H%M%S-%f.pcap"))
        self.status.set("Otwieranie źródła PCAP…")
        def report(msg):
            self.app.messages.put((self.status.set,msg))
        def done(msg):
            self.active = False
            self.notify(msg)
        fn = network.usbcap if usb else network.capture
        self.app.worker(lambda:fn(item,path,self.signal,report),done,done)

    def stop(self):
        if self.active:
            self.signal.set()
            self.status.set("Zamykanie i sprawdzanie PCAP…")

    def save_layout(self):
        try:
            current = screens.displays()
            save(self.layout,current)
            self.notify(f"Zapisano układ • {len(current)} ekranów")
        except Exception as exc:
            self.notify(str(exc))

    def restore_layout(self):
        try:
            saved = read(self.layout)
            operations = screens.plan(screens.displays(),saved)
            prompt = "\n".join(f"{name} → {d['x']}, {d['y']}  {'główny' if d['primary'] else ''}" for name,d in operations)
            if messagebox.askyesno("Przywrócić układ ekranów?",prompt,default="no"):
                screens.restore(saved)
                self.notify("Przywrócono i sprawdzono układ ekranów")
        except Exception as exc:
            self.notify(str(exc))


def show_usb_stats(parent, filename, stats, comparison):
    window = tk.Toplevel(parent)
    window.title("USBPcap • " + filename)
    window.columnconfigure(0, weight=1)
    window.rowconfigure(1, weight=1)
    if len(comparison) <= 150:
        ttk.Label(window, text=comparison, wraplength=600).grid(row=0, column=0, sticky="w", padx=12, pady=10)
    else:
        from tkinter.scrolledtext import ScrolledText
        details = ScrolledText(window, width=64, height=6, wrap="word")
        details.grid(row=0, column=0, sticky="ew", padx=12, pady=10)
        details.insert("1.0", comparison.replace(" • ", "\n"))
        details.configure(state="disabled")
    columns = ("ep", "packets", "rx", "tx", "truncated", "errors")
    table = ttk.Treeview(window, columns=columns, show="headings",
                         height=min(16, 1 + len(stats["endpoints"])))
    for key, title in zip(columns, ("Endpoint", "Rekordy", "RX (B)", "TX (B)", "Skrócone", "Błędy USB")):
        table.heading(key, text=title)
        table.column(key, width=108, anchor="e", minwidth=70)
    scroll = ttk.Scrollbar(window, command=table.yview)
    table.configure(yscrollcommand=scroll.set)
    table.grid(row=1, column=0, sticky="nsew", padx=(12, 0))
    scroll.grid(row=1, column=1, sticky="ns", padx=(0, 12))
    def add(key, title, row):
        table.insert("", "end", iid=key, values=[title] + [row[k] for k in columns[1:]])
    actions = ttk.Frame(window, name="actions")
    actions.grid(row=2, column=0, sticky="ew", padx=12, pady=10)
    groups = stats.get("by_device", {})
    ttk.Label(actions, text="Magistrala:adres  ").pack(side="left")
    picker = ttk.Combobox(actions, name="device", state="readonly", width=15,
                          values=["Wszystkie", *groups])
    picker.pack(side="left")
    picker.current(0)

    events = stats.get("failed_completions", [])
    if events:
        event_table = ttk.Treeview(window, name="events", show="headings", height=min(6, len(events)),
                                   columns=("record", "time", "device", "ep", "status"))
        for key, title in zip(event_table["columns"], ("Rekord", "Od startu (s)", "Bus:adres", "Endpoint", "Status USBD")):
            event_table.heading(key, text=title)
            event_table.column(key, width=122, minwidth=70, anchor="e")
        event_scroll = ttk.Scrollbar(window, command=event_table.yview)
        event_table.configure(yscrollcommand=event_scroll.set)
        event_table.grid(row=5, column=0, sticky="ew", padx=(12, 0), pady=(0, 8))
        event_scroll.grid(row=5, column=1, sticky="ns", padx=(0, 12), pady=(0, 8))
        event_label = ttk.Label(window)
        event_label.grid(row=4, column=0, sticky="w", padx=12, pady=(0, 4))
    gap = stats.get("longest_gap")
    if gap:
        text = (f"Najdłuższa przerwa w całym zapisie: {gap['gap_us']/1e6:.6f} s"
                f" (rekordy {gap['start_record']}–{gap['end_record']}).")
        ttk.Label(window, text=text).grid(row=6, column=0, sticky="w", padx=12, pady=(0, 8))
    if stats.get("timestamp_regressions"):
        ttk.Label(window, text="Uwaga: czas w nagraniu cofa się. Odstępy mogą być niemiarodajne.").grid(
            row=7, column=0, sticky="w", padx=12, pady=(0, 8))

    def display(event=None):
        items = table.get_children()
        if items:
            table.delete(*items)
        rows = groups.get(picker.get(), stats["endpoints"])
        total = stats if picker.current() == 0 else {
            k: sum(row[k] for row in rows.values()) for k in columns[1:]}
        if events:
            for item in event_table.get_children():
                event_table.delete(item)
            for entry in events:
                if picker.current() and entry["device"] != picker.get():
                    continue
                event_table.insert("", "end", values=(entry["record"], f"{entry['elapsed_us']/1e6:.6f}",
                    entry["device"], entry["endpoint"], entry["status"]))
            count = len(event_table.get_children())
            event_label.configure(text=f"Błędy i anulowania: {count} z {total['errors']} (limit 256 dla całego pliku)")
        add("total", "Łącznie", total)
        for ep, row in rows.items():
            add(ep, ep, row)

    picker.bind("<<ComboboxSelected>>", display)
    display()
    ttk.Label(window, text="Filtr zmienia tabele. Porównanie i eksport obejmują całe nagranie.").grid(
        row=3, column=0, sticky="w", padx=12, pady=(0, 8))

    def export(ext):
        from pathlib import Path
        target = filedialog.asksaveasfilename(parent=window, defaultextension=ext,
            initialfile=Path(filename).stem + "-audit" + ext,
            filetypes=[(ext[1:].upper(), "*" + ext)], confirmoverwrite=False)
        if not target:
            return
        try:
            network.export_usb(Path(target), stats, comparison)
        except FileExistsError:
            messagebox.showwarning("Eksport", "Plik istnieje. Wybierz inną nazwę.", parent=window)
        except (OSError, ValueError) as exc:
            messagebox.showerror("Eksport", str(exc), parent=window)
        else:
            messagebox.showinfo("Eksport", f"Zapisano {target}", parent=window)

    ttk.Button(actions, text="Zamknij", command=window.destroy).pack(side="right")
    for ext in (".csv", ".json"):
        ttk.Button(actions, text="Eksport " + ext[1:].upper(),
                   command=lambda suffix=ext: export(suffix)).pack(side="right", padx=4)
    window.bind("<Escape>", lambda event: window.destroy())
    return table
