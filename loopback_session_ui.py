"""Session control and timeline for the shared localhost read-only scanner."""
from datetime import datetime
import json
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from loopback_session import ObservationSession, series_segments
from loopback_session_export import export_csv_zip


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
        self.marker_label = tk.StringVar(master=self, value="Podłączono urządzenie")
        self.metric = tk.StringVar(master=self, value="Gniazda")
        self.status = tk.StringVar(master=self, value="Gotowy do obserwacji")
        self.detail_status = tk.StringVar(master=self, value="Wybierz odczyt, aby zobaczyć zmiany.")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)
        actions = ttk.Frame(self)
        actions.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        for i in range(5):
            actions.columnconfigure(i, weight=1, uniform="session")
        self.start_button = ttk.Button(actions, text="Start obserwacji", command=self.start)
        self.stop_button = ttk.Button(actions, text="Stop", command=self.stop)
        self.clear_button = ttk.Button(actions, text="Wyczyść", command=self.clear)
        self.export_button = ttk.Button(actions, text="Eksport JSON", command=self.export)
        self.csv_button = ttk.Button(actions, text="CSV ZIP", command=self.export_csv)
        for i, button in enumerate((self.start_button, self.stop_button, self.clear_button, self.export_button, self.csv_button)):
            button.grid(row=0, column=i, sticky="ew", padx=3, ipady=3)
        ttk.Label(actions, text="Interwał [s]:").grid(row=1, column=0, sticky="e", padx=3, pady=(6, 0))
        self.interval_box = ttk.Combobox(actions, textvariable=self.interval,
                                         values=[str(x) for x in self.model.INTERVALS],
                                         state="readonly", width=7)
        self.interval_box.grid(row=1, column=1, sticky="w", padx=3, pady=(6, 0))
        ttk.Checkbutton(actions, text="Śledź najnowszy", variable=self.follow,
                        command=self.follow_latest).grid(row=1, column=2, columnspan=2, sticky="w", pady=(6, 0))
        ttk.Label(actions, text="Znacznik:").grid(row=2, column=0, sticky="e", padx=3, pady=(5, 0))
        self.marker_box = ttk.Combobox(actions, textvariable=self.marker_label, values=(
            "Podłączono urządzenie", "Odłączono urządzenie", "Uruchomiono aplikację",
            "Zamknięto aplikację", "Własna obserwacja"), width=20)
        self.marker_box.grid(row=2, column=1, columnspan=3, sticky="ew", padx=3, pady=(5, 0))
        self.marker_box.bind("<Return>", lambda _: self.add_marker())
        self.marker_button = ttk.Button(actions, text="Dodaj znacznik", command=self.add_marker)
        self.marker_button.grid(row=2, column=4, sticky="ew", padx=3, pady=(5, 0))
        ttk.Label(self, textvariable=self.status, font=("Segoe UI", 10, "bold"),
                  wraplength=680).grid(row=1, column=0, sticky="w", pady=(0, 5))
        self.views = ttk.Notebook(self)
        self.views.grid(row=2, column=0, sticky="nsew")
        self.timeline_page = ttk.Frame(self.views)
        self.graph_page = ttk.Frame(self.views, padding=6)
        self.marker_page = ttk.Frame(self.views, padding=6)
        self.views.add(self.timeline_page, text="Oś czasu")
        self.views.add(self.graph_page, text="Wykres")
        self.views.add(self.marker_page, text="Znaczniki")
        panes = ttk.Panedwindow(self.timeline_page, orient="vertical")
        panes.pack(fill="both", expand=True)
        upper = ttk.LabelFrame(panes, text="Oś czasu odczytów")
        lower = ttk.LabelFrame(panes, text="Zmiany wybranego odczytu")
        panes.add(upper, weight=1)
        panes.add(lower, weight=1)
        self.timeline = self.make_table(upper, self.SAMPLE_COLUMNS)
        self.details = self.make_table(lower, self.DETAIL_COLUMNS)
        self.timeline.tag_configure("error", background="#fbecec", foreground="#7b2e2e")
        self.timeline.bind("<<TreeviewSelect>>", self.render_details)
        self.graph_page.rowconfigure(1, weight=1)
        self.graph_page.columnconfigure(0, weight=1)
        bar = ttk.Frame(self.graph_page)
        bar.grid(row=0, column=0, sticky="ew", pady=(0, 4))
        ttk.Label(bar, text="Wykres:").pack(side="left", padx=(0, 4))
        ttk.Combobox(bar, textvariable=self.metric, values=("Gniazda", "Zmiany"),
                     state="readonly", width=12).pack(side="left")
        self.canvas = tk.Canvas(self.graph_page, background="#ffffff", highlightthickness=1,
                                highlightbackground="#c6ced6", height=160)
        self.canvas.grid(row=1, column=0, sticky="nsew")
        self.canvas.bind("<Configure>", self.render_graph)
        self.metric.trace_add("write", self.render_graph)
        self.views.bind("<<NotebookTabChanged>>", self.render_graph)
        ttk.Label(self.graph_page, text="Fioletowe linie: znaczniki ręczne. Czerwone kreski: błędny odczyt. "
                  "Bez interpolacji przez luki.", wraplength=660).grid(row=2, column=0, sticky="w", pady=(4, 0))
        self.marker_page.columnconfigure(0, weight=1)
        self.marker_page.rowconfigure(0, weight=1)
        marker_area = ttk.Frame(self.marker_page)
        marker_area.grid(row=0, column=0, sticky="nsew")
        self.marker_table = self.make_table(marker_area, (("index", "#", 48), ("label", "Znacznik", 290),
                                            ("time", "Czas", 100), ("elapsed", "Od startu [s]", 110),
                                            ("sample", "Poprzedni odczyt", 135)))
        self.marker_table.bind("<Double-1>", self.show_marker_sample)
        ttk.Button(self.marker_page, text="Pokaż poprzedni odczyt", command=self.show_marker_sample).grid(
            row=1, column=0, sticky="w", pady=(5, 0))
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
                                (self.export_button, started), (self.csv_button, started),
                                (self.marker_button, running and len(self.model.markers) < self.model.marker_limit)):
            button.state(["!disabled" if enabled else "disabled"])
        self.interval_box.configure(state="disabled" if started else "readonly")
        self.marker_box.configure(state="normal" if running else "disabled")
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
        self.marker_table.delete(*self.marker_table.get_children())
        self.render_graph()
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
        self.render_graph()
        if not self.follow.get():
            self.render_details()
        self.set_busy(self.busy)

    def add_marker(self):
        if not self.model.running:
            return False
        try:
            item = self.model.add_marker(self.marker_label.get())
        except ValueError as exc:
            messagebox.showerror("Znacznik", str(exc), parent=self)
            return False
        self.marker_table.insert("", "end", iid=str(item["index"]), values=(
            item["index"], item["label"],
            datetime.fromisoformat(item["observed_at"]).astimezone().strftime("%H:%M:%S"),
            f"{item['elapsed_ms']/1000:.1f}", item["previous_sample_index"] or "—"))
        self.marker_table.see(str(item["index"]))
        self.render_graph()
        self.set_busy(self.busy)
        return True

    def show_marker_sample(self, *_):
        selection = self.marker_table.selection()
        if not selection:
            return
        item = self.model.markers[int(selection[0])-1]
        if item["previous_sample_index"] is None:
            messagebox.showinfo("Znacznik", "Dodano przed pierwszym zakończonym odczytem.", parent=self)
            return
        self.follow.set(False)
        self.views.select(self.timeline_page)
        iid = str(item["previous_sample_index"])
        self.timeline.selection_set(iid)
        self.timeline.see(iid)
        self.render_details()

    def render_graph(self, *_):
        canvas = self.canvas
        w, h = canvas.winfo_width(), canvas.winfo_height()
        if w < 200 or h < 110:
            return
        canvas.delete("all")
        metrics = (("tcp", "TCP", "#1565c0"), ("udp", "UDP", "#008a69")) if self.metric.get() == "Gniazda" else (
            ("appeared", "Nowe", "#008a69"), ("disappeared", "Usunięte", "#b43c3c"), ("changed", "Zmienione", "#1565c0"))
        samples, markers = self.model.samples, self.model.markers
        segments = [(label, color, series_segments(samples, key)) for key, label, color in metrics]
        peak = max((value for _, _, groups in segments for part in groups for _, value in part), default=0)
        ceiling = max(4, ((peak+3)//4)*4)
        max_time = max([1000] + [s["elapsed_ms"] for s in samples] + [m["elapsed_ms"] for m in markers])
        x0, x1, y0, y1 = 48, w-24, 30, h-32
        def xy(ms, value):
            return x0 + (x1-x0) * ms/max_time, y1 - (y1-y0) * value/ceiling
        for i in range(5):
            value = ceiling*i//4
            _, y = xy(0, value)
            canvas.create_line(x0, y, x1, y, fill="#e2e8f0")
            canvas.create_text(x0-7, y, text=str(value), anchor="e", fill="#293747")
        for i in range(3):
            ms = max_time*i/2
            x, _ = xy(ms, 0)
            canvas.create_text(x, y1+12, text=f"{ms/1000:.1f}", fill="#293747")
        canvas.create_text((x0+x1)/2, h-7, text="Czas od startu [s]", fill="#293747")
        lx = x0
        for label, color, _ in segments:
            canvas.create_line(lx, 13, lx+18, 13, width=3, fill=color)
            canvas.create_text(lx+23, 13, anchor="w", text=label, fill="#293747")
            lx += 105
        for sample in samples:
            if sample["status"] == "error":
                x, _ = xy(sample["elapsed_ms"], 0)
                canvas.create_line(x, y0, x, y1, fill="#b43c3c", dash=(2, 4))
        for marker in markers:
            x, _ = xy(marker["elapsed_ms"], 0)
            canvas.create_line(x, y0, x, y1, fill="#8250b4", dash=(4, 3))
        for _, color, groups in segments:
            for part in groups:
                points = [xy(ms, v) for ms, v in part]
                if len(points) > 1:
                    canvas.create_line(*[coord for point in points for coord in point], fill=color, width=2)
                for x, y in points:
                    canvas.create_oval(x-2, y-2, x+2, y+2, fill=color, outline=color)
        if not samples:
            canvas.create_text((x0+x1)/2, (y0+y1)/2, text="Brak odczytów", fill="#475569")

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
                        f"Zmienione {m.counts['changed']}  |  Błędy {m.errors}  |  Znaczniki {len(m.markers)}  |  Pominięte detale {m.dropped}")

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

    def export_csv(self):
        data = self.report()
        if data is None:
            return
        path = filedialog.asksaveasfilename(parent=self, defaultextension=".zip",
                                            initialfile="localhost-session-csv.zip",
                                            filetypes=[("ZIP CSV", "*.zip")])
        if path:
            try:
                export_csv_zip(path, data)
            except (OSError, ValueError) as exc:
                messagebox.showerror("Eksport CSV", str(exc), parent=self)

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
