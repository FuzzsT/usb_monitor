"""Session control and timeline for the shared localhost read-only scanner."""
from datetime import datetime
import json
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from loopback_session import ObservationSession


class SessionPanel(ttk.Frame):
    SAMPLE_COLUMNS = (("index", "#", 48), ("time", "Odczyt", 90), ("elapsed", "Od startu [s]", 105),
                      ("status", "Wynik", 95), ("rows", "Gniazda", 75), ("tcp", "TCP", 60),
                      ("udp", "UDP", 60), ("appeared", "Nowe", 65), ("disappeared", "Usunięte", 85),
                      ("changed", "Zmienione", 90), ("gap", "Luka", 58))
    DETAIL_COLUMNS = (("kind", "Zmiana", 100), ("protocol", "Protokół / IP", 105),
                      ("local", "Adres lokalny", 175), ("remote", "Druga strona", 175),
                      ("state", "Stan przed → po", 180), ("process", "Proces / PID", 200))

    def __init__(self, parent, refresh):
        super().__init__(parent, padding=8)
        self.model = ObservationSession()
        self.refresh = refresh
        self.busy = False
        self.interval = tk.StringVar(master=self, value="3")
        self.follow = tk.BooleanVar(master=self, value=True)
        self.status = tk.StringVar(master=self, value="Gotowy do obserwacji")
        self.detail_status = tk.StringVar(master=self, value="Wybierz odczyt, aby zobaczyć zmiany.")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)
        actions = ttk.Frame(self)
        actions.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        for i in range(4):
            actions.columnconfigure(i, weight=1, uniform="session")
        self.start_button = ttk.Button(actions, text="Start obserwacji", command=self.start)
        self.stop_button = ttk.Button(actions, text="Stop", command=self.stop)
        self.clear_button = ttk.Button(actions, text="Wyczyść", command=self.clear)
        self.export_button = ttk.Button(actions, text="Eksport JSON", command=self.export)
        for i, button in enumerate((self.start_button, self.stop_button, self.clear_button, self.export_button)):
            button.grid(row=0, column=i, sticky="ew", padx=3, ipady=3)
        ttk.Label(actions, text="Interwał [s]:").grid(row=1, column=0, sticky="e", padx=3, pady=(6, 0))
        self.interval_box = ttk.Combobox(actions, textvariable=self.interval,
                                         values=[str(x) for x in self.model.INTERVALS],
                                         state="readonly", width=7)
        self.interval_box.grid(row=1, column=1, sticky="w", padx=3, pady=(6, 0))
        ttk.Checkbutton(actions, text="Śledź najnowszy", variable=self.follow,
                        command=self.follow_latest).grid(row=1, column=2, columnspan=2, sticky="w", pady=(6, 0))
        ttk.Label(self, textvariable=self.status, font=("Segoe UI", 10, "bold"),
                  wraplength=680).grid(row=1, column=0, sticky="w", pady=(0, 5))
        panes = ttk.Panedwindow(self, orient="vertical")
        panes.grid(row=2, column=0, sticky="nsew")
        upper = ttk.LabelFrame(panes, text="Oś czasu odczytów")
        lower = ttk.LabelFrame(panes, text="Zmiany wybranego odczytu")
        panes.add(upper, weight=1)
        panes.add(lower, weight=1)
        self.timeline = self.make_table(upper, self.SAMPLE_COLUMNS)
        self.details = self.make_table(lower, self.DETAIL_COLUMNS)
        self.timeline.tag_configure("error", background="#fbecec", foreground="#7b2e2e")
        self.timeline.bind("<<TreeviewSelect>>", self.render_details)
        ttk.Label(self, textvariable=self.detail_status, wraplength=680).grid(row=3, column=0, sticky="w", pady=(5, 0))
        ttk.Label(self, text="Metadane gniazd, nie pakiety. Limit: 300 odczytów i 10 000 ostatnich zmian. "
                            "Interwał liczony od końca odczytu.", wraplength=680).grid(row=4, column=0, sticky="w")
        self.set_busy(False)

    @staticmethod
    def make_table(parent, columns):
        parent.rowconfigure(0, weight=1)
        parent.columnconfigure(0, weight=1)
        table = ttk.Treeview(parent, columns=[x[0] for x in columns], show="headings",
                             selectmode="browse", style="Localhost.Treeview", height=5)
        for key, title, width in columns:
            table.heading(key, text=title)
            table.column(key, width=width, minwidth=45, stretch=False)
        sy = ttk.Scrollbar(parent, orient="vertical", command=table.yview)
        sx = ttk.Scrollbar(parent, orient="horizontal", command=table.xview)
        table.configure(yscrollcommand=sy.set, xscrollcommand=sx.set)
        table.grid(row=0, column=0, sticky="nsew")
        sy.grid(row=0, column=1, sticky="ns")
        sx.grid(row=1, column=0, sticky="ew")
        return table

    def set_busy(self, busy):
        self.busy = busy
        started = self.model.started_at is not None
        running = self.model.running
        for button, enabled in ((self.start_button, not busy and not started),
                                (self.stop_button, running), (self.clear_button, started and not running),
                                (self.export_button, started)):
            button.state(["!disabled" if enabled else "disabled"])
        self.interval_box.configure(state="disabled" if started else "readonly")
        self.render_status()

    def start(self):
        if self.busy or self.model.started_at is not None:
            return False
        self.model.start(int(self.interval.get()))
        self.set_busy(False)
        if not self.refresh():
            self.model.stop("scan_unavailable")
            self.set_busy(False)
            return False
        return True

    def stop(self):
        self.model.stop()
        self.set_busy(self.busy)

    def clear(self, confirm=True):
        if self.model.running or self.model.started_at is None:
            return
        if confirm and not messagebox.askyesno("Sesja", "Usunąć zapisaną w pamięci sesję?", parent=self):
            return
        self.model.clear()
        self.timeline.delete(*self.timeline.get_children())
        self.details.delete(*self.details.get_children())
        self.detail_status.set("Wybierz odczyt, aby zobaczyć zmiany.")
        self.set_busy(self.busy)

    def record(self, report, error):
        sample = self.model.record(report, error)
        if sample is None:
            return
        values = (sample["index"], datetime.fromisoformat(sample["observed_at"]).astimezone().strftime("%H:%M:%S"),
                  f"{sample['elapsed_ms']/1000:.1f}", "BŁĄD" if error is not None else "OK",
                  sample["rows"], sample["tcp"], sample["udp"], sample["appeared"],
                  sample["disappeared"], sample["changed"], sample["gap_errors"])
        self.timeline.insert("", "end", iid=str(sample["index"]),
                             values=tuple("—" if x is None else x for x in values),
                             tags=("error",) if error is not None else ())
        self.follow_latest()
        if not self.follow.get():
            self.render_details()
        self.set_busy(self.busy)

    def follow_latest(self):
        if self.follow.get() and self.model.samples:
            iid = str(self.model.samples[-1]["index"])
            self.timeline.selection_set(iid)
            self.timeline.see(iid)
            self.render_details()

    def render_status(self):
        m = self.model
        if m.started_at is None:
            self.status.set("Gotowy do obserwacji")
            return
        reasons = {"manual": "Zatrzymano", "sample_limit": "Limit odczytów", "scan_unavailable": "Odczyt niedostępny"}
        state = "REJESTRACJA" if m.running else reasons.get(m.stop_reason, "Zakończono")
        self.status.set(f"{state}  |  Odczyty {len(m.samples)}/{m.sample_limit}  |  "
                        f"Nowe {m.counts['appeared']} • Usunięte {m.counts['disappeared']} • "
                        f"Zmienione {m.counts['changed']}  |  Błędy {m.errors}  |  Pominięte detale {m.dropped}")

    def render_details(self, *_):
        self.details.delete(*self.details.get_children())
        selection = self.timeline.selection()
        if not selection:
            return
        idx = int(selection[0])
        item = self.model.samples[idx-1]
        if item["status"] == "error":
            self.detail_status.set(f"Odczyt {idx}: błąd — " + item["error"])
            return
        changes = self.model.events_for(idx)
        total = sum(item[k] for k in ("appeared", "disappeared", "changed"))
        names = {"appeared": "Nowe", "disappeared": "Usunięte", "changed": "Zmienione"}
        for event in changes[:2000]:
            old, new = event["before"], event["after"]
            row = new or old
            state = (old["state"] if old else "—") + " → " + (new["state"] if new else "—")
            process = f"{row['process'] or '—'} / {row['pid'] if row['pid'] is not None else '—'}"
            self.details.insert("", "end", values=(names[event["kind"]],
                                row["protocol"] + " / " + row["family"], row["local"],
                                row["remote"] or "—", state, process))
        if item["previous_observed_at"] is None:
            self.detail_status.set(f"Odczyt {idx}: punkt odniesienia ({item['rows']} gniazd).")
        else:
            self.detail_status.set(f"Odczyt {idx}: {min(len(changes), 2000)}/{total} widocznych zmian"
                                   f" • {total-len(changes)} usuniętych szczegółów • luka błędów: {item['gap_errors']}")

    def report(self):
        return self.model.report()

    def export(self):
        data = self.report()
        if data is None:
            return
        path = filedialog.asksaveasfilename(parent=self, defaultextension=".json",
                                            initialfile="localhost-session.json",
                                            filetypes=[("JSON", "*.json")])
        if path:
            try:
                Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8")
            except OSError as exc:
                messagebox.showerror("Eksport sesji", str(exc), parent=self)
