"""Responsive localhost inventory, observed change history and isolated self-test."""
from datetime import datetime
import json
import queue
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import loopback_diag
from lab_ui import LabPanel
from loopback_ab_ui import ABPanel
from loopback_session_ui import SessionPanel


def display_time(iso):
    return datetime.fromisoformat(iso).astimezone().strftime("%H:%M:%S")


class LoopbackWindow:
    COLUMNS = (
        ("protocol", "Protokół", 80), ("family", "IP", 55),
        ("local", "Adres lokalny", 190), ("remote", "Druga strona", 190),
        ("state", "Stan", 120), ("scope", "Zakres", 95),
        ("pid", "PID", 65), ("process", "Proces", 170),
    )
    HISTORY_COLUMNS = (
        ("time", "Godzina", 88), ("kind", "Zmiana", 115),
        ("protocol", "Protokół / IP", 100), ("local", "Adres lokalny", 185),
        ("remote", "Druga strona", 185), ("state", "Stan (poprz. → nowy)", 190),
        ("process", "Proces / PID", 180),
    )
    TEST_COLUMNS = (
        ("family", "IP", 65), ("protocol", "Protokół", 85),
        ("address", "Adres", 120), ("port", "Port", 75), ("status", "Wynik", 125),
        ("elapsed_ms", "Czas [ms]", 100), ("detail", "Szczegóły", 260),
    )

    def __init__(self, parent, storage_path=None):
        self.window = tk.Toplevel(parent)
        self.window.title("USB Emulator • Diagnostyka localhost")
        self.window.geometry("1110x720")
        self.window.minsize(760, 540)
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.result = queue.Queue(1)
        self.probe_result = queue.Queue(1)
        self.report = None
        self.history = loopback_diag.History()
        self.probes = []
        self.probe_busy = False
        self.busy = False
        self.capture_slot = None
        self.auto = tk.BooleanVar(master=self.window, value=False)
        self.wildcard = tk.BooleanVar(master=self.window, value=True)
        self.protocol = tk.StringVar(master=self.window, value="Wszystkie")
        self.query = tk.StringVar(master=self.window)
        self.status = tk.StringVar(master=self.window, value="Odczyt połączeń…")
        self.summary = tk.StringVar(master=self.window, value="Brak migawki")
        self.history_summary = tk.StringVar(master=self.window, value="Brak historii")
        self.probe_status = tk.StringVar(master=self.window, value="Gotowy do testu")
        style = ttk.Style(self.window)
        style.configure("Localhost.Treeview", rowheight=27, font=("Segoe UI", 10))
        style.configure("Localhost.Treeview.Heading", font=("Segoe UI", 10, "bold"))
        box = ttk.Frame(self.window, padding=12)
        box.pack(fill="both", expand=True)
        box.columnconfigure(0, weight=1)
        box.rowconfigure(2, weight=1)
        ttk.Label(box, text="Diagnostyka lokalna TCP / UDP",
                  font=("Segoe UI", 15, "bold")).grid(row=0, column=0, sticky="w", pady=(0, 3))
        controls = ttk.Frame(box)
        controls.grid(row=1, column=0, sticky="ew", pady=(8, 8))
        for i in range(3):
            controls.columnconfigure(i, weight=1, uniform="actions")
        self.refresh_button = ttk.Button(controls, text="Odśwież połączenia", command=self.refresh)
        self.refresh_button.grid(row=0, column=0, sticky="ew", padx=(0, 4), ipady=3)
        self.export_button = ttk.Button(controls, text="Eksport raportu JSON", command=self.export,
                                        state="disabled")
        self.export_button.grid(row=0, column=1, sticky="ew", padx=4, ipady=3)
        ttk.Checkbutton(controls, text="Auto co 3 s", variable=self.auto).grid(row=0, column=2, sticky="w", padx=4)

        self.tabs = ttk.Notebook(box)
        self.tabs.grid(row=2, column=0, sticky="nsew")
        endpoints, history, test = [ttk.Frame(self.tabs, padding=8) for _ in range(3)]
        for widget, name in ((endpoints, "Połączenia"), (history, "Historia zmian"), (test, "Test TCP / UDP")):
            self.tabs.add(widget, text=name)
            widget.columnconfigure(0, weight=1)
            widget.rowconfigure(1, weight=1)
        self.lab = LabPanel(self.tabs, storage_path=storage_path)
        self.tabs.add(self.lab, text="Symulator LAB")
        self.ab = ABPanel(self.tabs, self.refresh)
        self.tabs.add(self.ab, text="Porównanie A/B")
        self.session = SessionPanel(self.tabs, self.refresh)
        self.tabs.add(self.session, text="Sesja obserwacji")
        filters = ttk.Frame(endpoints)
        filters.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        filters.columnconfigure(1, weight=1)
        ttk.Label(filters, text="Szukaj:").grid(row=0, column=0, padx=(0, 5))
        ttk.Entry(filters, textvariable=self.query).grid(row=0, column=1, sticky="ew")
        combo = ttk.Combobox(filters, textvariable=self.protocol, values=("Wszystkie", "TCP", "UDP"),
                             state="readonly", width=12)
        combo.grid(row=0, column=2, padx=8)
        ttk.Checkbutton(filters, text="Pokaż wildcard", variable=self.wildcard).grid(row=0, column=3, sticky="w")
        self.table = self.make_table(endpoints, self.COLUMNS)
        self.table.tag_configure("loopback", background="#edf5ff", foreground="#172c42")
        self.table.tag_configure("wildcard", background="#fff4dc", foreground="#473915")
        ttk.Label(endpoints, textvariable=self.summary, font=("Segoe UI", 10, "bold")).grid(row=2, column=0, sticky="w", pady=(5, 2))
        ttk.Label(endpoints, text="Wildcard (0.0.0.0 / ::): nasłuch nie jest ograniczony do localhost.",
                  wraplength=690).grid(row=3, column=0, sticky="w", pady=(3, 0))

        history_bar = ttk.Frame(history)
        history_bar.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        history_bar.columnconfigure(0, weight=1)
        ttk.Label(history_bar, textvariable=self.history_summary).grid(row=0, column=0, sticky="w")
        ttk.Button(history_bar, text="Wyczyść historię", command=self.clear_history).grid(row=0, column=1, sticky="e")
        self.history_table = self.make_table(history, self.HISTORY_COLUMNS)
        for tag, color, fg in (("appeared", "#e4f5e7", "#155c30"),
                               ("disappeared", "#fbecec", "#7b2e2e"),
                               ("changed", "#e6efff", "#234a76")):
            self.history_table.tag_configure(tag, background=color, foreground=fg)
        ttk.Label(history, text="Zmiany między migawkami, nie dokładne czasy otwarcia i zamknięcia gniazd. "
                               "Pierwsza migawka to punkt odniesienia; maksymalnie 1000 zmian.",
                  wraplength=690).grid(row=2, column=0, sticky="w", pady=(5, 0))

        probe_bar = ttk.Frame(test)
        probe_bar.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        probe_bar.columnconfigure(1, weight=1)
        self.probe_button = ttk.Button(probe_bar, text="Uruchom test lokalny", command=self.start_probe)
        self.probe_button.grid(row=0, column=0, sticky="w", ipady=3)
        ttk.Label(probe_bar, textvariable=self.probe_status).grid(row=0, column=1, sticky="w", padx=10)
        self.probe_table = self.make_table(test, self.TEST_COLUMNS)
        for tag, color, fg in (("pass", "#e4f5e7", "#155c30"), ("error", "#fbecec", "#7b2e2e"),
                               ("unavailable", "#fff4dc", "#473915")):
            self.probe_table.tag_configure(tag, background=color, foreground=fg)
        ttk.Label(test, text="Test PING/PONG sprawdza własne tymczasowe gniazda na portach przydzielonych przez system. "
                            "Nie łączy się z cudzymi usługami ani nie testuje protokołu konkretnego urządzenia.",
                  wraplength=690).grid(row=2, column=0, sticky="w", pady=(5, 0))

        ttk.Label(box, textvariable=self.status, wraplength=690).grid(row=3, column=0, sticky="w", pady=(8, 0))
        ttk.Label(box, text="Metadane bez treści pakietów. Krótkotrwałe lub niedostępne połączenia mogą zostać pominięte.",
                  wraplength=690).grid(row=4, column=0, sticky="w", pady=(4, 0))
        for var in (self.query, self.protocol, self.wildcard):
            var.trace_add("write", self.render)
        self.last_refresh = 0
        self.refresh()
        self.timer = self.window.after(150, self.poll)

    @staticmethod
    def make_table(parent, columns):
        panel = ttk.Frame(parent)
        panel.grid(row=1, column=0, sticky="nsew")
        panel.rowconfigure(0, weight=1)
        panel.columnconfigure(0, weight=1)
        table = ttk.Treeview(panel, columns=[c[0] for c in columns], show="headings",
                             style="Localhost.Treeview")
        for key, heading, width in columns:
            table.heading(key, text=heading)
            table.column(key, width=width, minwidth=50, stretch=False)
        sy = ttk.Scrollbar(panel, orient="vertical", command=table.yview)
        sx = ttk.Scrollbar(panel, orient="horizontal", command=table.xview)
        table.configure(yscrollcommand=sy.set, xscrollcommand=sx.set)
        table.grid(row=0, column=0, sticky="nsew")
        sy.grid(row=0, column=1, sticky="ns")
        sx.grid(row=1, column=0, sticky="ew")
        return table

    def refresh(self, slot=None):
        if self.busy or (slot == 'B' and self.ab.model.baseline is None):
            return False
        self.busy = True
        self.capture_slot = slot
        self.ab.set_busy(True)
        self.session.set_busy(True)
        self.refresh_button.state(["disabled"])
        self.status.set("Odczyt połączeń…")

        def worker():
            try:
                self.result.put((loopback_diag.snapshot(), None))
            except Exception as exc:
                self.result.put((None, str(exc)))

        threading.Thread(target=worker, daemon=True).start()
        return True

    def start_probe(self):
        if self.probe_busy:
            return
        self.probe_busy = True
        self.probe_button.state(["disabled"])
        self.probe_status.set("Testowanie IPv4 i IPv6…")

        def worker():
            try:
                self.probe_result.put((loopback_diag.self_test_all(), None))
            except Exception as exc:
                self.probe_result.put((None, str(exc)))

        threading.Thread(target=worker, daemon=True).start()

    def poll(self):
        try:
            report, error = self.result.get_nowait()
        except queue.Empty:
            pass
        else:
            self.busy = False
            slot, self.capture_slot = self.capture_slot, None
            self.last_refresh = time.monotonic()
            self.refresh_button.state(["!disabled"])
            if error is not None:
                self.status.set("Błąd odczytu: " + error + " (ostatnia migawka pozostaje widoczna)")
                self.auto.set(False)
            else:
                self.history.observe(report)
                self.report = report
                self.export_button.state(["!disabled"])
                self.status.set("Zaktualizowano: " + display_time(report["observed_at"]))
                self.render()
                self.render_history()
                if slot is not None:
                    self.ab.capture(slot, report)
            self.ab.set_busy(False)
            self.session.record(report, error)
            self.session.set_busy(False)
        try:
            probes, error = self.probe_result.get_nowait()
        except queue.Empty:
            pass
        else:
            self.probe_busy = False
            self.probe_button.state(["!disabled"])
            if error is not None:
                self.probe_status.set("Błąd testu: " + error)
            else:
                self.probes = probes
                self.render_probes()
                self.export_button.state(["!disabled"])
        if self.lab.server is not None:
            self.export_button.state(["!disabled"])
        interval = self.session.model.interval_s if self.session.model.running else 3
        if (self.session.model.running or self.auto.get()) and not self.busy and time.monotonic() - self.last_refresh >= interval:
            self.refresh()
        self.timer = self.window.after(150, self.poll)

    def render(self, *_):
        if self.report is None:
            return
        rows = loopback_diag.matching_rows(self.report, self.query.get(), self.protocol.get(), self.wildcard.get())
        self.table.delete(*self.table.get_children())
        for row in rows:
            values = [row[key] if row[key] not in ("", None) else "—" for key, _, _ in self.COLUMNS]
            self.table.insert("", "end", values=values, tags=(row["scope"],))
        total = len(self.report["rows"])
        local = sum(r["scope"] == "loopback" for r in self.report["rows"])
        self.summary.set(f"Wyświetlono {len(rows)} / {total} • localhost {local} • wildcard {total-local}")

    def render_history(self):
        self.history_table.delete(*self.history_table.get_children())
        names = dict(appeared="Pojawiło się", disappeared="Zniknęło", changed="Zmiana")
        for event in reversed(self.history.events):
            old, new = event["before"], event["after"]
            row = new or old
            state = (old["state"] if old else "—") + " → " + (new["state"] if new else "—")
            process = f"{row['process'] or '—'} / {row['pid'] if row['pid'] is not None else '—'}"
            values = (display_time(event["observed_at"]), names[event["kind"]],
                      row["protocol"] + " / " + row["family"], row["local"], row["remote"] or "—", state, process)
            self.history_table.insert("", "end", values=values, tags=(event["kind"],))
        self.history_summary.set(f"Zmiany: {len(self.history.events)} • pominięte najstarsze: {self.history.dropped}")

    def clear_history(self):
        self.history.clear()
        self.render_history()

    def render_probes(self):
        self.probe_table.delete(*self.probe_table.get_children())
        names = dict(pass_="PASS", error="BŁĄD", unavailable="NIEDOSTĘPNE")
        names["pass"] = names.pop("pass_")
        for probe in self.probes:
            values = [names[probe[key]] if key == "status" else probe[key] if probe[key] is not None else "—"
                      for key, _, _ in self.TEST_COLUMNS]
            self.probe_table.insert("", "end", values=values, tags=(probe["status"],))
        passed = sum(p["status"] == "pass" for p in self.probes)
        unavailable = sum(p["status"] == "unavailable" for p in self.probes)
        self.probe_status.set(f"PASS {passed} • niedostępne {unavailable} • błędy {len(self.probes)-passed-unavailable}")

    def export(self):
        lab = self.lab.report()
        if self.report is None and not self.probes and lab is None:
            return
        path = filedialog.asksaveasfilename(parent=self.window, defaultextension=".json",
                                            initialfile="localhost-report.json",
                                            filetypes=[("JSON", "*.json")])
        if path:
            try:
                report = dict(self.report or {})
                report.update(schema=2, history=list(self.history.events), history_dropped=self.history.dropped,
                              self_tests=self.probes, lab=lab, comparison=self.ab.report(),
                              observation=self.session.report())
                Path(path).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
                self.status.set("Zapisano raport: " + Path(path).name)
            except OSError as exc:
                messagebox.showerror("Eksport", str(exc), parent=self.window)

    def close(self):
        self.window.after_cancel(self.timer)
        self.session.model.stop("window_closed")
        self.lab.close()
        self.window.destroy()
