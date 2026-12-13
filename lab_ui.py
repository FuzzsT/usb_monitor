"""GUI for the isolated synthetic localhost device."""
from dataclasses import replace
from datetime import datetime
import queue
import threading
import tkinter as tk
from tkinter import filedialog, ttk
import lab_scenario
from lab_editor import ScenarioEditor
from lab_storage import PersistentHistory
from lab_history_ui import HistoryWindow

from lab_simulator import COMMANDS, LabServer


class LabPanel(ttk.Frame):
    def __init__(self, parent, storage_path=None):
        super().__init__(parent, padding=8)
        self.server = None
        self.editor = None
        self.history = PersistentHistory(storage_path)
        self.history_window = None
        self.result = queue.Queue()
        self.busy = False
        self.rendered = None
        self.profile = lab_scenario.demo()
        self.scenario_result = None
        self.cancel = None
        self.profile_title = tk.StringVar(master=self, value=self.profile.name)
        self.repeats = tk.StringVar(master=self, value=str(self.profile.repeats))
        self.protocol = tk.StringVar(master=self, value="TCP")
        self.family = tk.StringVar(master=self, value="IPv4")
        self.delay = tk.StringVar(master=self, value="100")
        self.command = tk.StringVar(master=self, value="PING")
        self.endpoint = tk.StringVar(master=self, value="Serwer zatrzymany")
        self.metrics = tk.StringVar(master=self, value="Stan —  |  Żądania 0  |  Błędy 0")
        self.feedback = tk.StringVar(master=self, value="Wybierz protokół i uruchom symulator.")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(5, weight=1)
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
        self.scenario_button = ttk.Button(requests, text="Uruchom scenariusz", command=self.scenario, state="disabled")
        self.scenario_button.grid(row=0, column=3, sticky="ew", padx=(0, 6))
        self.cancel_button = ttk.Button(requests, text="Anuluj test", command=self.cancel_scenario, state="disabled")
        self.cancel_button.grid(row=0, column=4, sticky="ew")

        profiles = ttk.Frame(self)
        profiles.grid(row=4, column=0, sticky="ew", pady=(0, 8))
        profiles.columnconfigure(0, weight=1)
        ttk.Label(profiles, textvariable=self.profile_title, wraplength=450, font=("Segoe UI", 10, "bold")).grid(row=0, column=0, sticky="w")
        ttk.Label(profiles, text="Powtórz:").grid(row=0, column=1, padx=(5, 3))
        self.repeat_entry = ttk.Spinbox(profiles, from_=1, to=5, textvariable=self.repeats, width=4)
        self.repeat_entry.grid(row=0, column=2, padx=(0, 6))
        profile_buttons = ttk.Frame(profiles)
        profile_buttons.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(4, 0))
        self.load_button = ttk.Button(profile_buttons, text="Wczytaj JSON", command=self.load_profile)
        self.save_button = ttk.Button(profile_buttons, text="Zapisz JSON", command=self.save_profile)
        self.default_button = ttk.Menubutton(profile_buttons, text="Biblioteka LAB")
        menu = tk.Menu(self.default_button, tearoff=False)
        for preset in lab_scenario.presets():
            menu.add_command(label=preset.name, command=lambda profile=preset: self.apply_preset(profile))
        self.default_button.configure(menu=menu)
        self.editor_button = ttk.Button(profile_buttons, text="Edytuj scenariusz", command=self.open_editor)
        self.history_button = ttk.Button(profile_buttons, text="Historia testów", command=self.open_history)
        for i, button in enumerate((self.load_button, self.save_button, self.default_button, self.editor_button, self.history_button)):
            profile_buttons.columnconfigure(i, weight=1, uniform="profiles")
            button.grid(row=0, column=i, sticky="ew", padx=2, ipady=2)

        self.log_tabs = ttk.Notebook(self)
        self.log_tabs.grid(row=5, column=0, sticky="nsew")
        log = ttk.Frame(self.log_tabs)
        self.results_tab = ttk.Frame(self.log_tabs)
        self.log_tabs.add(log, text="Dziennik LAB")
        self.log_tabs.add(self.results_tab, text="Scenariusz / wyniki")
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
        self.results_tab.rowconfigure(0, weight=1)
        self.results_tab.columnconfigure(0, weight=1)
        self.results = ttk.Treeview(self.results_tab, style="Localhost.Treeview", show="headings",
                                    columns=("step", "command", "expected", "actual", "status", "ms"))
        for key, label, width in (("step", "Seria / krok", 90), ("command", "Komenda", 90),
                                  ("expected", "Oczekiwane", 190), ("actual", "Otrzymane", 190),
                                  ("status", "Wynik", 90), ("ms", "Czas [ms]", 85)):
            self.results.heading(key, text=label)
            self.results.column(key, width=width, minwidth=60, stretch=False)
        self.results.tag_configure("PASS", background="#e4f5e7", foreground="#155c30")
        self.results.tag_configure("FAIL", background="#fbecec", foreground="#7b2e2e")
        sy = ttk.Scrollbar(self.results_tab, orient="vertical", command=self.results.yview)
        sx = ttk.Scrollbar(self.results_tab, orient="horizontal", command=self.results.xview)
        self.results.configure(yscrollcommand=sy.set, xscrollcommand=sx.set)
        self.results.grid(row=0, column=0, sticky="nsew")
        sy.grid(row=0, column=1, sticky="ns")
        sx.grid(row=1, column=0, sticky="ew")
        self.render_scenario()
        self.repeats.trace_add("write", self.preview_repeats)
        ttk.Label(self, textvariable=self.feedback, wraplength=680).grid(row=6, column=0, sticky="w", pady=(6, 2))
        ttk.Label(self, text="Własny protokół LAB: polecenia zakończone LF, np. LAB:PING. "
                             "NEXT zwiększa licznik tylko w stanie ACTIVE. Port wybiera system.",
                  wraplength=680).grid(row=7, column=0, sticky="w")
        self.timer = self.after(150, self.poll)

    def set_controls(self):
        running = self.server is not None and self.server.running
        editing = self.editor is not None
        self.start_button.configure(state="disabled" if running or editing else "normal")
        self.stop_button.configure(state="normal" if running else "disabled")
        self.copy_button.configure(state="normal" if running else "disabled")
        self.proto_entry.configure(state="disabled" if running or editing else "readonly")
        self.family_entry.configure(state="disabled" if running or editing else "readonly")
        self.delay_entry.configure(state="disabled" if running or editing else "normal")
        state = "normal" if running and not self.busy else "disabled"
        self.send_button.configure(state=state)
        self.scenario_button.configure(state=state)
        self.cancel_button.configure(state="normal" if self.busy and self.cancel is not None else "disabled")
        self.repeat_entry.configure(state="disabled" if self.busy or editing else "normal")
        self.load_button.configure(state="disabled" if running or self.busy or editing else "normal")
        self.default_button.configure(state="disabled" if running or self.busy or editing else "normal")
        self.save_button.configure(state="disabled" if self.busy or editing else "normal")
        self.editor_button.configure(state="disabled" if running or self.busy or editing else "normal")

    def start(self):
        if self.editor is not None or (self.server is not None and self.server.running):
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
        self.cancel = None
        self.scenario_result = None
        self.preview_repeats()
        self.rendered = None
        host, port = server.address[:2]
        address = f"[{host}]:{port}" if ":" in host else f"{host}:{port}"
        self.endpoint.set(f"{server.protocol} • {address}")
        self.feedback.set("Uruchomiono własny port testowy.")
        self.set_controls()
        self.render()

    def stop_server(self):
        if self.cancel is not None:
            self.cancel.set()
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

    def preview_repeats(self, *_):
        if self.busy or self.scenario_result is not None:
            return
        try:
            self.render_scenario(self.current_profile())
        except (ValueError, TypeError):
            pass

    def current_profile(self):
        return replace(self.profile, protocol=self.protocol.get(), family=self.family.get(),
                       delay_ms=int(self.delay.get()), repeats=int(self.repeats.get())).validate()

    def apply_profile(self, profile):
        self.profile = profile
        self.protocol.set(profile.protocol)
        self.family.set(profile.family)
        self.delay.set(str(profile.delay_ms))
        self.repeats.set(str(profile.repeats))
        self.profile_title.set(profile.name)
        self.scenario_result = None
        self.render_scenario()
        self.log_tabs.select(self.results_tab)

    def open_editor(self):
        if self.editor is not None:
            self.editor.window.lift()
            return
        if self.busy or (self.server and self.server.running):
            return
        try:
            profile = self.current_profile()
        except ValueError as exc:
            self.feedback.set("Błąd profilu: " + str(exc))
            return
        self.editor = ScenarioEditor(self, profile, self.editor_applied, self.editor_closed)
        self.set_controls()

    def editor_applied(self, profile):
        self.apply_profile(profile)
        self.feedback.set("Zastosowano zmiany scenariusza. Zapisz JSON, aby zachować plik.")

    def editor_closed(self):
        self.editor = None
        self.set_controls()

    def apply_preset(self, profile):
        if self.busy or self.editor is not None or (self.server and self.server.running):
            return
        try:
            chosen = replace(profile, protocol=self.protocol.get(), family=self.family.get(),
                             delay_ms=int(self.delay.get()), repeats=int(self.repeats.get())).validate()
            self.apply_profile(chosen)
            self.feedback.set("Wczytano gotowy scenariusz z biblioteki.")
        except ValueError as exc:
            self.feedback.set("Błąd ustawień: " + str(exc))

    def open_history(self):
        if self.history_window is not None:
            self.history_window.window.lift()
            return
        self.history_window = HistoryWindow(self, self.history, self.history_closed)

    def history_closed(self):
        self.history_window = None

    def restore_demo(self):
        if not self.busy and self.editor is None and not (self.server and self.server.running):
            self.apply_profile(lab_scenario.demo())
            self.feedback.set("Przywrócono scenariusz demo.")

    def load_profile(self):
        if self.busy or self.editor is not None or (self.server and self.server.running):
            return
        path = filedialog.askopenfilename(parent=self, filetypes=[("Scenariusz JSON", "*.json")])
        if path:
            try:
                self.apply_profile(lab_scenario.Scenario.load(path))
                self.feedback.set("Wczytano scenariusz.")
            except (OSError, ValueError, TypeError) as exc:
                self.feedback.set("Błąd profilu: " + str(exc))

    def save_profile(self):
        try:
            profile = self.current_profile()
        except (ValueError, TypeError) as exc:
            self.feedback.set("Błąd profilu: " + str(exc))
            return
        path = filedialog.asksaveasfilename(parent=self, defaultextension=".json",
                                            initialfile="lab-scenario.json", filetypes=[("JSON", "*.json")])
        if path:
            try:
                profile.save(path)
                self.feedback.set("Zapisano scenariusz.")
            except OSError as exc:
                self.feedback.set("Błąd zapisu: " + str(exc))

    def scenario(self):
        server = self.server
        if self.busy or server is None or not server.running:
            return
        try:
            profile = self.current_profile()
        except ValueError as exc:
            self.feedback.set("Błąd profilu: " + str(exc))
            return
        self.busy = True
        self.cancel = threading.Event()
        cancel = self.cancel
        self.scenario_result = None
        self.render_scenario(profile)
        self.log_tabs.select(self.results_tab)
        self.set_controls()
        self.feedback.set(f"Test: {len(profile.steps) * profile.repeats} operacji…")

        def worker():
            try:
                result = lab_scenario.run(server, profile, cancel)
                self.result.put((server, None, None, result))
            except Exception as exc:
                self.result.put((server, None, str(exc), None))

        threading.Thread(target=worker, daemon=True).start()

    def cancel_scenario(self):
        if self.cancel is not None:
            self.cancel.set()
            self.feedback.set("Anulowanie po bieżącej operacji…")

    def render_scenario(self, profile=None):
        self.results.delete(*self.results.get_children())
        if self.scenario_result is not None:
            for row in self.scenario_result["rows"]:
                values = (f"{row['repetition']} / {row['step']}", row["command"], row["expected"],
                          row["actual"] or row["detail"], row["status"], row["elapsed_ms"])
                self.results.insert("", "end", values=values, tags=(row["status"],))
        else:
            profile = profile or self.profile
            for repetition in range(1, profile.repeats + 1):
                for i, step in enumerate(profile.steps, start=1):
                    self.results.insert("", "end", values=(f"{repetition} / {i}", step.command,
                                                             step.expected, "—", "OCZEKUJE", "—"))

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
                self.result.put((server, replies[-1], None, None))
            except Exception as exc:
                self.result.put((server, None, str(exc), None))

        threading.Thread(target=worker, daemon=True).start()

    def poll(self):
        while True:
            try:
                server, reply, error, scenario_result = self.result.get_nowait()
            except queue.Empty:
                break
            if scenario_result is not None:
                self.history.add(scenario_result)
                if self.history_window is not None:
                    self.history_window.refresh()
            if self.server is server:
                self.busy = False
                self.cancel = None
                if scenario_result is not None:
                    self.scenario_result = scenario_result
                    self.render_scenario()
                    result = scenario_result
                    self.feedback.set(f"Scenariusz: PASS {result['passed']} / {result['planned']} • "
                                      f"FAIL {result['failed']} • {'anulowano' if result['cancelled'] else 'zakończono'}" +
                                      (" • zapisano w historii" if self.history.enabled else " • historia tylko w pamięci"))
                elif server.running:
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
                    scenario_result=self.scenario_result, run_history=self.history.snapshot(),
                    **self.server.state.snapshot())

    def close(self):
        self.after_cancel(self.timer)
        if self.editor is not None:
            self.editor.close()
        if self.history_window is not None:
            self.history_window.close()
        if self.cancel is not None:
            self.cancel.set()
        if self.server is not None:
            self.server.close()
