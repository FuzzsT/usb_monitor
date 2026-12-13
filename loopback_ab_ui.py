"""Explicit before/after endpoint comparison, with independent filters."""
from datetime import datetime
import json
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from loopback_diag import MAX_IMPORT_BYTES, SnapshotComparison, group_changes


class ABPanel(ttk.Frame):
    LABELS = {"Wszystkie": "all", "Nowe": "appeared", "Usunięte": "disappeared", "Zmienione": "changed"}
    NAMES = {"appeared": "Nowe", "disappeared": "Usunięte", "changed": "Zmienione"}
    COLUMNS = (("kind", "Zmiana", 100), ("proto", "Protokół / IP", 110),
               ("local", "Adres lokalny", 175), ("remote", "Druga strona", 175),
               ("state", "Stan A → B", 210), ("process", "Proces / PID A → B", 240),
               ("scope", "Zakres", 95))

    VIEWS = {"Szczegóły": "detail", "Procesy": "process", "Porty lokalne": "port"}
    COUNTS = (("appeared", "Nowe", 82), ("disappeared", "Usunięte", 88),
              ("changed", "Zmienione", 96), ("total", "Razem", 82))
    GROUP_COLUMNS = {
        "process": (("process", "Proces", 230), ("pid", "PID", 90)) + COUNTS,
        "port": (("protocol", "Protokół", 95), ("family", "IP", 70), ("port", "Port lokalny", 115),
                 ("scope", "Zakres", 100)) + COUNTS,
    }
    MAX_VISIBLE = 2000

    def __init__(self, parent, refresh):
        super().__init__(parent, padding=8)
        self.model = SnapshotComparison()
        self.refresh = refresh
        self.busy = False
        self.query = tk.StringVar(master=self)
        self.kind = tk.StringVar(master=self, value="Wszystkie")
        self.proto = tk.StringVar(master=self, value="Wszystkie")
        self.wildcard = tk.BooleanVar(master=self, value=True)
        self.view = tk.StringVar(master=self, value="Szczegóły")
        self.current_view = None
        self.imported = False
        self.status = tk.StringVar(master=self)
        self.summary = tk.StringVar(master=self)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(3, weight=1)
        actions = ttk.Frame(self)
        actions.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        for i in range(5):
            actions.columnconfigure(i, weight=1, uniform="capture")
        self.a = ttk.Button(actions, text="A · Przed", command=lambda: self.refresh("A"))
        self.b = ttk.Button(actions, text="B · Po", command=lambda: self.refresh("B"))
        self.reset = ttk.Button(actions, text="Wyczyść", command=self.clear)
        self.save = ttk.Button(actions, text="Eksport A/B JSON", command=self.export)
        self.load_button = ttk.Button(actions, text="Wczytaj JSON", command=self.import_file)
        for i, button in enumerate((self.a, self.b, self.reset, self.save, self.load_button)):
            button.grid(row=0, column=i, sticky="ew", padx=3, ipady=4)
        ttk.Label(self, textvariable=self.status, font=("Segoe UI", 10, "bold"),
                  wraplength=680).grid(row=1, column=0, sticky="w", pady=(0, 6))
        filters = ttk.Frame(self)
        filters.grid(row=2, column=0, sticky="ew", pady=(0, 6))
        filters.columnconfigure(1, weight=1)
        ttk.Label(filters, text="Proces / port:").grid(row=0, column=0, sticky="w", padx=(0, 4))
        ttk.Entry(filters, textvariable=self.query).grid(row=0, column=1, sticky="ew")
        ttk.Combobox(filters, textvariable=self.kind, values=list(self.LABELS),
                     width=12, state="readonly").grid(row=0, column=2, padx=4)
        ttk.Combobox(filters, textvariable=self.proto, values=("Wszystkie", "TCP", "UDP"),
                     width=10, state="readonly").grid(row=0, column=3, padx=4)
        ttk.Checkbutton(filters, text="Wildcard", variable=self.wildcard).grid(row=0, column=4)
        ttk.Label(filters, text="Widok:").grid(row=1, column=0, sticky="w", pady=(5, 0))
        ttk.Combobox(filters, textvariable=self.view, values=list(self.VIEWS),
                     width=18, state="readonly").grid(row=1, column=1, sticky="w", pady=(5, 0))
        area = ttk.Frame(self)
        area.grid(row=3, column=0, sticky="nsew")
        area.rowconfigure(0, weight=1)
        area.columnconfigure(0, weight=1)
        self.table = ttk.Treeview(area, columns=[c[0] for c in self.COLUMNS],
                                  show="headings", style="Localhost.Treeview")
        sy = ttk.Scrollbar(area, orient="vertical", command=self.table.yview)
        sx = ttk.Scrollbar(area, orient="horizontal", command=self.table.xview)
        self.table.configure(yscrollcommand=sy.set, xscrollcommand=sx.set)
        self.table.grid(row=0, column=0, sticky="nsew")
        sy.grid(row=0, column=1, sticky="ns")
        sx.grid(row=1, column=0, sticky="ew")
        for tag, bg, fg in (("appeared", "#e4f5e7", "#155c30"), ("disappeared", "#fbecec", "#7b2e2e"),
                            ("changed", "#e6efff", "#234a76")):
            self.table.tag_configure(tag, background=bg, foreground=fg)
        ttk.Label(self, textvariable=self.summary).grid(row=4, column=0, sticky="w", pady=(6, 2))
        ttk.Label(self, text="Porównanie czasowe, nie dowód przynależności portu do urządzenia. "
                            "Bez treści pakietów; krótkie połączenia mogą być pominięte.",
                  wraplength=670).grid(row=5, column=0, sticky="w")
        for var in (self.query, self.kind, self.proto, self.wildcard, self.view):
            var.trace_add("write", self.render)
        self.render()
        self.set_busy(False)

    def set_busy(self, busy):
        self.busy = busy
        for button, enabled in ((self.a, not busy), (self.load_button, not busy), (self.b, not busy and self.model.baseline is not None),
                                (self.reset, not busy and self.model.baseline is not None),
                                (self.save, not busy and self.model.baseline is not None)):
            button.state(["!disabled" if enabled else "disabled"])

    def capture(self, slot, report):
        self.model.capture(slot, report)
        if slot == "A":
            self.imported = False
        self.render()
        self.set_busy(self.busy)

    def clear(self):
        self.model.clear()
        self.imported = False
        self.render()
        self.set_busy(self.busy)

    def report(self):
        return self.model.report()

    @staticmethod
    def stamp(report):
        if report is None:
            return "—"
        return datetime.fromisoformat(report["observed_at"]).astimezone().strftime("%Y-%m-%d %H:%M:%S")

    @staticmethod
    def process(row):
        return f"{row['process'] or '—'} / {row['pid'] if row['pid'] is not None else '—'}" if row else "—"

    def render(self, *_):
        baseline, after = self.model.baseline, self.model.after
        source = "  •  A z pliku" if self.imported else ""
        self.status.set(f"A: {self.stamp(baseline)}   •   B: {self.stamp(after)}" + source)
        self.table.delete(*self.table.get_children())
        events = self.model.matching(self.query.get(), self.LABELS[self.kind.get()],
                                     self.proto.get(), self.wildcard.get())
        view = self.VIEWS[self.view.get()]
        columns = self.COLUMNS if view == "detail" else self.GROUP_COLUMNS[view]
        if view != self.current_view:
            self.table.configure(columns=[c[0] for c in columns])
            for key, label, width in columns:
                self.table.heading(key, text=label)
                self.table.column(key, width=width, minwidth=50, stretch=False)
            self.current_view = view
        if view != "detail":
            rows = group_changes(events, view)
            for row in rows[:self.MAX_VISIBLE]:
                values = tuple(row[key] if row[key] not in (None, "") else "—" for key, _, _ in columns)
                self.table.insert("", "end", values=values)
            visible = f"{min(len(rows), self.MAX_VISIBLE)} / {len(rows)} grup"
        else:
            visible = f"{min(len(events), self.MAX_VISIBLE)} / {len(events)} zmian"
        for event in (events[:self.MAX_VISIBLE] if view == "detail" else []):
            old, new = event["before"], event["after"]
            row = new or old
            state = (old["state"] if old else "—") + " → " + (new["state"] if new else "—")
            old_process, new_process = self.process(old), self.process(new)
            process = old_process if old_process == new_process else old_process + " → " + new_process
            self.table.insert("", "end", tags=(event["kind"],), values=(
                self.NAMES[event["kind"]], row["protocol"] + " / " + row["family"],
                row["local"], row["remote"] or "—", state, process, row["scope"]))
        if baseline is None:
            self.summary.set("Zapisz A przed podłączeniem urządzenia lub uruchomieniem aplikacji.")
        elif after is None:
            self.summary.set(f"A: {len(baseline['rows'])} wpisów. Wykonaj działanie, następnie zapisz B.")
        else:
            counts = {k: sum(e["kind"] == k for e in self.model.changes) for k in self.NAMES}
            self.summary.set(f"A: {len(baseline['rows'])} | B: {len(after['rows'])} | "
                             f"Nowe {counts['appeared']} • Usunięte {counts['disappeared']} • "
                             f"Zmienione {counts['changed']} | Widoczne: {visible}")

    def load_document(self, document):
        if self.busy:
            raise ValueError("Trwa pobieranie migawki")
        self.model.load_document(document)
        self.imported = True
        self.render()
        self.set_busy(False)

    def import_file(self):
        if self.busy:
            return
        path = filedialog.askopenfilename(parent=self, filetypes=[("JSON", "*.json")])
        if not path:
            return
        try:
            with open(path, "rb") as stream:
                raw = stream.read(MAX_IMPORT_BYTES + 1)
            if len(raw) > MAX_IMPORT_BYTES:
                raise ValueError("Plik przekracza limit 16 MiB")
            self.load_document(json.loads(raw))
        except (OSError, ValueError, RecursionError) as exc:
            messagebox.showerror("Import A/B", str(exc), parent=self)

    def export(self):
        report = self.report()
        if report is None:
            return
        path = filedialog.asksaveasfilename(parent=self, defaultextension=".json",
                                            initialfile="localhost-comparison.json",
                                            filetypes=[("JSON", "*.json")])
        if path:
            try:
                Path(path).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
            except OSError as exc:
                messagebox.showerror("Eksport A/B", str(exc), parent=self)
