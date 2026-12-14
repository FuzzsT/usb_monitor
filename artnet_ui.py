"""Tk front end for passive Art-Net monitoring and the isolated self-test."""
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import artnet
import connection_audit


class ArtNet:
    def __init__(self, app, book):
        self.app = app
        self.signal = None
        self.testing = False
        self.probing = False
        self.auditing = False
        page = ttk.Frame(book, padding=12)
        book.add(page, text="   Art-Net   ")
        ttk.Label(page, text="Diagnostyka Art-Net (odbiór UDP, bez fizycznego wyjścia DMX)").pack(anchor="w")
        bar = ttk.Frame(page)
        bar.pack(fill="x", pady=12)
        ttk.Label(bar, text="Lokalny IPv4").pack(side="left")
        self.host = ttk.Entry(bar, width=17)
        self.host.insert(0, "0.0.0.0")
        self.host.pack(side="left", padx=6)
        self.start_button = ttk.Button(bar, text="Inicjuj odbiór", command=self.start)
        self.start_button.pack(side="left", padx=3)
        ttk.Button(bar, text="Stop", command=self.stop).pack(side="left", padx=3)
        self.test_button = ttk.Button(bar, text="Test lokalny", command=self.test)
        self.test_button.pack(side="left", padx=3)
        probe = ttk.Frame(page)
        probe.pack(fill="x", pady=(0, 8))
        ttk.Label(probe, text="IP node (unicast)").pack(side="left")
        self.target = ttk.Entry(probe, width=17)
        self.target.pack(side="left", padx=6)
        self.probe_button = ttk.Button(probe, text="ArtPoll • sprawdź połączenie", command=self.probe)
        self.probe_button.pack(side="left", padx=3)
        audit_bar = ttk.Frame(page)
        audit_bar.pack(fill="x", pady=(0, 8))
        ttk.Button(audit_bar, text="Analizuj ZIP diagnostyczny", command=self.import_archive).pack(side="left", padx=3)
        ttk.Button(audit_bar, text="Porównaj raporty gniazd JSON", command=self.import_endpoints).pack(side="left", padx=3)
        self.stream_table = None
        self.details_request = threading.Event()
        self.last_details = None
        self.details_button = ttk.Button(audit_bar, text="Strumienie DMX", command=self.details)
        self.details_button.pack(side="left", padx=3)
        self.state = tk.StringVar(value="STOPPED • port UDP 6454")
        self.stats = tk.StringVar(value="Brak pomiaru")
        self.result = tk.StringVar(value="Test lokalny nie został uruchomiony.")
        ttk.Label(page, textvariable=self.state, font=("Segoe UI", 13, "bold"), wraplength=800).pack(anchor="w", pady=6)
        ttk.Label(page, textvariable=self.stats, font=("Consolas", 11), wraplength=800).pack(anchor="w", pady=8)
        ttk.Label(page, textvariable=self.result, wraplength=800).pack(anchor="w", pady=6)
        ttk.Label(page, text=("0.0.0.0 nasłuchuje na wszystkich kartach. Wpisz konkretny lokalny adres "
                              "IPv4, aby ograniczyć nasłuch. Tryb pasywny nie odpowiada na ArtPoll. "
                              "Jeżeli inna aplikacja zajmuje UDP 6454, użyj osobnego komputera. "
                              "Test lokalny nie potwierdza wyjścia grandMA3 ani dostępnych parametrów."),
                  wraplength=790).pack(anchor="w", pady=8)

    def import_archive(self):
        if self.auditing:
            return
        path = filedialog.askopenfilename(parent=self.app.root, title="Archiwum USB Monitor",
                                          filetypes=[("Archiwa ZIP", "*.zip")])
        if path:
            self.run_audit(lambda:connection_audit.format_report(connection_audit.audit(path)))

    def import_endpoints(self):
        if self.auditing:
            return
        chosen = []
        for title in ("Raport PRZED", "Raport PO"):
            path = filedialog.askopenfilename(parent=self.app.root, title=title,
                                              filetypes=[("Raport JSON", "*.json")])
            if not path:
                return
            chosen.append(path)
        self.run_audit(lambda:connection_audit.compare_endpoints(*chosen))

    def run_audit(self, fn):
        self.auditing = True
        self.result.set("INITIALIZING • analiza offline…")
        def done(report):
            self.auditing = False
            self.result.set("Raport analizy offline gotowy.")
            win = tk.Toplevel(self.app.root)
            win.title("Raport połączenia")
            win.geometry("850x500")
            view = tk.Text(win, wrap="word", font=("Consolas", 10))
            scroll = ttk.Scrollbar(win, command=view.yview)
            view.configure(yscrollcommand=scroll.set)
            scroll.pack(side="right", fill="y")
            view.pack(fill="both", expand=True)
            view.insert("1.0", report)
            view.config(state="disabled")
        def failed(error):
            self.auditing = False
            self.result.set("FAIL • " + error)
            self.app.note(error)
        self.app.worker(fn, done, failed)

    def display_details(self):
        if self.stream_table is None or not self.stream_table.winfo_exists():
            self.stream_table = stream_window(self.app.root, *self.last_details, refresh=self.details)
        else:
            self.stream_table.replace_snapshot(*self.last_details)
            self.stream_table.master.lift()

    def details(self):
        if self.signal is not None and not self.signal.is_set():
            self.details_button.configure(state="disabled")
            self.details_request.set()
        elif self.last_details is not None:
            self.display_details()
        else:
            self.result.set("Rozpocznij odbiór Art-Net, aby zobaczyć strumienie.")

    def start(self):
        if self.signal is not None or self.probing:
            return
        host = self.host.get().strip()
        if self.stream_table is not None and self.stream_table.winfo_exists():
            self.stream_table.replace_snapshot([], 0)
        self.last_details = None
        self.details_request.clear()
        signal = self.signal = threading.Event()
        self.start_button.configure(state="disabled")
        self.probe_button.configure(state="disabled")
        self.host.configure(state="disabled")
        self.state.set("INITIALIZING • otwieranie UDP 6454…")
        self.stats.set("Oczekiwanie na bind")
        def report(data):
            self.app.messages.put((self.update, data))
        def done(error):
            self.signal = None
            self.details_button.configure(state="normal")
            self.start_button.configure(state="normal")
            self.probe_button.configure(state="normal")
            self.host.configure(state="normal")
            self.state.set("ERROR • " + error if error else "STOPPED • port zwolniony")
            if error:
                self.app.note("Art-Net: " + error)
        self.app.worker(lambda:artnet.receive(host, signal, report, details_request=self.details_request), done, done)

    def update(self, data):
        if "rows" in data:
            self.last_details = (data["rows"], data["evicted"])
            if data["requested"] or (self.stream_table is not None and self.stream_table.winfo_exists()):
                self.details_button.configure(state="normal")
                self.display_details()
        if self.signal is None or self.signal.is_set():
            return
        host, port = data["endpoint"]
        self.state.set(f"{data['status']} • UDP {host}:{port}")
        silent = ", ".join(f"{host} U{u}" for host, u in data["silent"])
        if data["stale"] > len(data["silent"]):
            silent += f" (+{data['stale'] - len(data['silent'])})"
        if data["evicted"]:
            silent += f"  • poza historią {data['evicted']}"
        self.stats.set(f"ArtPoll: {data['poll']}   ArtPollReply: {data['reply']}   ArtDMX: {data['dmx']}\n"
                       f"Błędne: {data['invalid']}   Inne: {data['other']}\n"
                       f"Ostatni Art-Net: {data['peer'] or '—'}   Ostatni DMX: {data['dmx_peer'] or '—'}\n"
                       f"Strumienie aktywne: {data['active']}   Wygasłe: {data['stale']}   {silent}\n"
                       f"Universe (Art-Net): {data['universe']}   Kanały: {data['channels']}   "
                       f"Wiek DMX (s): {data['age']}")

    def stop(self):
        if self.signal is not None:
            self.signal.set()
            self.state.set("STOPPING…")

    def probe(self):
        if self.signal is not None or self.probing or self.testing:
            return
        host, target = self.host.get().strip(), self.target.get().strip()
        self.probing = True
        self.start_button.configure(state="disabled")
        self.probe_button.configure(state="disabled")
        self.test_button.configure(state="disabled")
        self.result.set("INITIALIZING • wysyłam pojedynczy ArtPoll…")
        def finish(result):
            self.probing = False
            self.start_button.configure(state="normal")
            self.probe_button.configure(state="normal")
            self.test_button.configure(state="normal")
            self.result.set(result)
            self.app.note(result)
        self.app.worker(lambda:artnet.probe_node(host, target), finish,
                        lambda error:finish("FAIL • " + error))

    def test(self):
        if self.testing or self.probing:
            return
        self.testing = True
        self.test_button.configure(state="disabled")
        self.result.set("INITIALIZING • test na 127.0.0.1…")
        def finish(result):
            self.testing = False
            self.test_button.configure(state="normal")
            self.result.set(result)
            self.app.note(result)
        self.app.worker(artnet.selftest, finish, lambda error:finish("FAIL • " + error))


def stream_window(parent, rows, evicted, refresh=None):
    from pathlib import Path
    win = tk.Toplevel(parent)
    win.title("ArtDMX • stan w chwili pomiaru")
    bar = ttk.Frame(win, name="bar", padding=8)
    bar.pack(fill="x")
    stale = tk.BooleanVar(win, False)
    count = tk.StringVar(win)
    columns = ("ip", "universe", "state", "frames", "size", "age")
    table = ttk.Treeview(win, columns=columns, show="headings", height=16)
    for key, title in zip(columns, ("Źródło IPv4", "Universe", "Stan", "Ramki", "Kanały", "Wiek (ms)")):
        table.heading(key, text=title)
        table.column(key, width=145 if key == "ip" else 100, anchor="center")
    scroll = ttk.Scrollbar(win, command=table.yview)
    table.configure(yscrollcommand=scroll.set)
    scroll.pack(side="right", fill="y")
    table.pack(fill="both", expand=True)

    def visible():
        return [r for r in rows if r[2] == "STALE"] if stale.get() else rows

    def draw():
        children = table.get_children()
        if children:
            table.delete(*children)
        selected = visible()
        for row in selected:
            table.insert("", "end", values=row)
        count.set(f"Widoczne {len(selected)} / {len(rows)} • poza historią {evicted}")

    def replace_snapshot(new_rows, new_evicted):
        nonlocal rows, evicted
        top = table.yview()[0]
        rows, evicted = new_rows, new_evicted
        draw()
        table.yview_moveto(top)

    table.replace_snapshot = replace_snapshot
    if refresh:
        ttk.Button(bar, name="refresh", text="Odśwież", command=refresh).pack(side="left")

    def export():
        selected = visible()
        target = filedialog.asksaveasfilename(parent=win, defaultextension=".csv",
            filetypes=[("CSV", "*.csv")], initialfile="ArtDMX.csv", confirmoverwrite=False)
        if target:
            try:
                artnet.export_streams(Path(target), selected)
            except FileExistsError:
                messagebox.showwarning("CSV", "Wybierz nową nazwę pliku.", parent=win)
            except OSError as error:
                messagebox.showerror("CSV", str(error), parent=win)

    ttk.Checkbutton(bar, name="only_stale", text="Tylko wygasłe", variable=stale,
                    command=draw).pack(side="left")
    ttk.Label(bar, textvariable=count).pack(side="left", padx=10)
    ttk.Button(bar, text="Eksport widocznych do CSV", command=export).pack(side="right")
    draw()
    return table
