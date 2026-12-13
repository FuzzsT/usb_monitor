"""GUI for the isolated synthetic localhost device."""
from datetime import datetime
import queue
import threading
import tkinter as tk
from tkinter import ttk

from lab_simulator import COMMANDS, LabServer


class LabPanel(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent, padding=8)
        self.server = None
        self.result = queue.Queue()
        self.busy = False
        self.rendered = None
        self.protocol = tk.StringVar(master=self, value="TCP")
        self.family = tk.StringVar(master=self, value="IPv4")
        self.delay = tk.StringVar(master=self, value="100")
        self.command = tk.StringVar(master=self, value="PING")
        self.endpoint = tk.StringVar(master=self, value="Serwer zatrzymany")
        self.metrics = tk.StringVar(master=self, value="Stan —  |  Żądania 0  |  Błędy 0")
        self.feedback = tk.StringVar(master=self, value="Wybierz protokół i uruchom symulator.")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(4, weight=1)
        settings = ttk.LabelFrame(self, text="Konfiguracja urządzenia testowego", padding=8)
        settings.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        settings.columnconfigure(1, weight=1)
        settings.columnconfigure(3, weight=1)
        settings.columnconfigure(5, weight=1)
        ttk.Label(settings, text="Protokół").grid(row=0, column=0, padx=(0, 5))
        self.proto_entry = ttk.Combobox(settings, values=("TCP", "UDP"), textvariable=self.protocol,
                                        state="readonly", width=9)
        self.proto_entry.grid(row=0, column=1, sticky="ew", padx=(0, 8))
        ttk.Label(settings, text="IP").grid(row=0, column=2, padx=(0, 5))
        self.family_entry = ttk.Combobox(settings, values=("IPv4", "IPv6"), textvariable=self.family,
                                         state="readonly", width=9)
        self.family_entry.grid(row=0, column=3, sticky="ew", padx=(0, 8))
        ttk.Label(settings, text="Opóźnienie [ms]").grid(row=0, column=4, padx=(0, 5))
        self.delay_entry = ttk.Spinbox(settings, from_=0, to=2000, increment=50,
                                       textvariable=self.delay, width=7)
        self.delay_entry.grid(row=0, column=5, sticky="ew")

        buttons = ttk.Frame(self)
        buttons.grid(row=1, column=0, sticky="ew", pady=(0, 5))
        for i in range(3):
            buttons.columnconfigure(i, weight=1, uniform="lab")
        self.start_button = ttk.Button(buttons, text="Uruchom LAB", command=self.start)
        self.stop_button = ttk.Button(buttons, text="Zatrzymaj", command=self.stop_server, state="disabled")
        self.copy_button = ttk.Button(buttons, text="Kopiuj adres", command=self.copy_address, state="disabled")
        for i, button in enumerate((self.start_button, self.stop_button, self.copy_button)):
            button.grid(row=0, column=i, sticky="ew", padx=2, ipady=3)

        status = ttk.Frame(self)
        status.grid(row=2, column=0, sticky="ew", pady=(0, 5))
        ttk.Label(status, textvariable=self.endpoint, font=("Segoe UI", 12, "bold")).pack(anchor="w")
        ttk.Label(status, textvariable=self.metrics).pack(anchor="w")

        requests = ttk.Frame(self)
        requests.grid(row=3, column=0, sticky="ew", pady=(0, 8))
        requests.columnconfigure(1, weight=1)
        ttk.Label(requests, text="Komenda LAB:").grid(row=0, column=0, padx=(0, 5))
        self.command_entry = ttk.Combobox(requests, values=COMMANDS, textvariable=self.command, state="readonly")
        self.command_entry.grid(row=0, column=1, sticky="ew", padx=(0, 6))
        self.send_button = ttk.Button(requests, text="Wyślij", command=self.send, state="disabled")
        self.send_button.grid(row=0, column=2, sticky="ew", padx=(0, 6))
        self.scenario_button = ttk.Button(requests, text="Scenariusz demo", command=self.scenario, state="disabled")
        self.scenario_button.grid(row=0, column=3, sticky="ew")

        log = ttk.Frame(self)
        log.grid(row=4, column=0, sticky="nsew")
        log.rowconfigure(0, weight=1)
        log.columnconfigure(0, weight=1)
        self.table = ttk.Treeview(log, style="Localhost.Treeview", show="headings",
                                  columns=("time", "command", "reply"))
        for key, label, width in (("time", "Godzina", 95),
                                  ("command", "Komenda", 125), ("reply", "Odpowiedź", 320)):
            self.table.heading(key, text=label)
            self.table.column(key, width=width, minwidth=70, stretch=key == "reply")
        self.table.tag_configure("error", background="#fbecec", foreground="#7b2e2e")
        self.table.tag_configure("ok", background="#e4f5e7", foreground="#155c30")
        scrollbar = ttk.Scrollbar(log, orient="vertical", command=self.table.yview)
        self.table.configure(yscrollcommand=scrollbar.set)
        self.table.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns")
        ttk.Label(self, textvariable=self.feedback, wraplength=680).grid(row=5, column=0, sticky="w", pady=(6, 2))
        ttk.Label(self, text="Własny protokół LAB: polecenia zakończone LF, np. LAB:PING. "
                             "NEXT zwiększa licznik tylko w stanie ACTIVE. Port wybiera system.",
                  wraplength=680).grid(row=6, column=0, sticky="w")
        self.timer = self.after(150, self.poll)

    def set_controls(self):
        running = self.server is not None and self.server.running
        self.start_button.configure(state="disabled" if running else "normal")
        self.stop_button.configure(state="normal" if running else "disabled")
        self.copy_button.configure(state="normal" if running else "disabled")
        self.proto_entry.configure(state="disabled" if running else "readonly")
        self.family_entry.configure(state="disabled" if running else "readonly")
        self.delay_entry.configure(state="disabled" if running else "normal")
        state = "normal" if running and not self.busy else "disabled"
        self.send_button.configure(state=state)
        self.scenario_button.configure(state=state)

    def start(self):
        if self.server is not None and self.server.running:
            return
        if self.server is not None:
            self.server.close()
        try:
            server = LabServer(self.protocol.get(), self.family.get(), int(self.delay.get()))
            server.start()
        except (OSError, ValueError, RuntimeError) as exc:
            self.feedback.set("Nie można uruchomić: " + str(exc))
            return
        self.server = server
        self.busy = False
        self.rendered = None
        host, port = server.address[:2]
        address = f"[{host}]:{port}" if ":" in host else f"{host}:{port}"
        self.endpoint.set(f"{server.protocol} • {address}")
        self.feedback.set("Uruchomiono własny port testowy.")
        self.set_controls()
        self.render()

    def stop_server(self):
        if self.server is not None:
            self.server.close()
        self.busy = False
        self.endpoint.set("Serwer zatrzymany")
        self.feedback.set("Zatrzymano sesję LAB.")
        self.set_controls()
        self.render()

    def copy_address(self):
        if self.server is not None and self.server.running:
            host, port = self.server.address[:2]
            address = f"[{host}]:{port}" if ":" in host else f"{host}:{port}"
            self.clipboard_clear()
            self.clipboard_append(address)
            self.feedback.set("Skopiowano adres " + address)

    def send(self):
        self.run_commands((self.command.get(),))

    def scenario(self):
        self.run_commands(("RESET", "STATUS", "NEXT", "START", "NEXT", "NEXT", "STOP", "STATUS"))

    def run_commands(self, commands):
        server = self.server
        if self.busy or server is None or not server.running:
            return
        self.busy = True
        self.set_controls()
        self.feedback.set("Wysyłanie poleceń LAB…")

        def worker():
            try:
                replies = [server.request(cmd) for cmd in commands]
                self.result.put((server, replies[-1], None))
            except Exception as exc:
                self.result.put((server, None, str(exc)))

        threading.Thread(target=worker, daemon=True).start()

    def poll(self):
        while True:
            try:
                server, reply, error = self.result.get_nowait()
            except queue.Empty:
                break
            if self.server is server and server.running:
                self.busy = False
                self.feedback.set("Błąd: " + error if error else "Odpowiedź: " + reply)
        if self.server is not None and self.server.failure:
            self.endpoint.set("Serwer zatrzymany z błędem")
            self.feedback.set(self.server.failure)
        self.set_controls()
        self.render()
        self.timer = self.after(150, self.poll)

    def render(self):
        if self.server is None:
            return
        snapshot = self.server.state.snapshot()
        self.metrics.set(f"Stan {snapshot['state']}  |  Żądania {snapshot['requests']}  |  "
                         f"Błędy {snapshot['errors']}  |  Licznik {snapshot['sequence']}")
        marker = (id(self.server), snapshot["requests"])
        if self.rendered == marker:
            return
        self.rendered = marker
        self.table.delete(*self.table.get_children())
        for event in reversed(snapshot["events"]):
            stamp = datetime.fromisoformat(event["at"]).astimezone().strftime("%H:%M:%S")
            tag = "error" if event["reply"].startswith("LAB:ERROR") else "ok"
            self.table.insert("", "end", values=(stamp, event["command"], event["reply"]), tags=(tag,))

    def report(self):
        if self.server is None:
            return None
        return dict(protocol=self.server.protocol, family=self.server.family,
                    port=self.server.address[1], address=self.server.address[0],
                    running=self.server.running, delay_ms=self.server.delay_ms,
                    **self.server.state.snapshot())

    def close(self):
        self.after_cancel(self.timer)
        if self.server is not None:
            self.server.close()
