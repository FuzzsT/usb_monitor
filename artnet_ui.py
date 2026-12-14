"""Tk front end for passive Art-Net monitoring and the isolated self-test."""
import threading
import tkinter as tk
from tkinter import ttk, filedialog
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

    def start(self):
        if self.signal is not None or self.probing:
            return
        host = self.host.get().strip()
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
            self.start_button.configure(state="normal")
            self.probe_button.configure(state="normal")
            self.host.configure(state="normal")
            self.state.set("ERROR • " + error if error else "STOPPED • port zwolniony")
            if error:
                self.app.note("Art-Net: " + error)
        self.app.worker(lambda:artnet.receive(host, signal, report), done, done)

    def update(self, data):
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
