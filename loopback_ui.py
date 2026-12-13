"""Responsive read-only localhost inventory window."""
import json
import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import loopback_diag


class LoopbackWindow:
    COLUMNS = (
        ("protocol", "Protokół", 75), ("family", "IP", 55),
        ("local", "Adres lokalny", 195), ("remote", "Druga strona", 195),
        ("state", "Stan", 115), ("scope", "Zakres", 100),
        ("pid", "PID", 65), ("process", "Proces", 170),
    )

    def __init__(self, parent):
        self.window = tk.Toplevel(parent)
        self.window.title("USB Emulator • Diagnostyka localhost")
        self.window.geometry("1040x570")
        self.window.minsize(660, 420)
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.result = queue.Queue(1)
        self.report = None
        self.busy = False
        self.auto = tk.BooleanVar(master=self.window, value=False)
        self.wildcard = tk.BooleanVar(master=self.window, value=True)
        self.protocol = tk.StringVar(master=self.window, value="Wszystkie")
        self.query = tk.StringVar(master=self.window)
        self.status = tk.StringVar(master=self.window, value="Odczyt połączeń…")
        self.summary = tk.StringVar(master=self.window, value="Brak migawki")
        box = ttk.Frame(self.window, padding=12)
        box.pack(fill="both", expand=True)
        box.columnconfigure(0, weight=1)
        box.rowconfigure(3, weight=1)
        ttk.Label(box, text="Połączenia lokalne TCP / UDP",
                  font=("Segoe UI", 14, "bold")).grid(row=0, column=0, sticky="w")
        controls = ttk.Frame(box)
        controls.grid(row=1, column=0, sticky="ew", pady=(8, 4))
        for i in range(3):
            controls.columnconfigure(i, weight=1, uniform="actions")
        self.refresh_button = ttk.Button(controls, text="Odśwież", command=self.refresh)
        self.refresh_button.grid(row=0, column=0, sticky="ew", padx=(0, 4))
        self.export_button = ttk.Button(controls, text="Eksport migawki JSON", command=self.export,
                                        state="disabled")
        self.export_button.grid(row=0, column=1, sticky="ew", padx=4)
        ttk.Checkbutton(controls, text="Auto co 3 s", variable=self.auto).grid(row=0, column=2, sticky="w", padx=4)
        filters = ttk.Frame(box)
        filters.grid(row=2, column=0, sticky="ew", pady=(0, 8))
        filters.columnconfigure(1, weight=1)
        ttk.Label(filters, text="Szukaj:").grid(row=0, column=0, padx=(0, 5))
        ttk.Entry(filters, textvariable=self.query).grid(row=0, column=1, sticky="ew")
        combo = ttk.Combobox(filters, textvariable=self.protocol, values=("Wszystkie", "TCP", "UDP"),
                             state="readonly", width=12)
        combo.grid(row=0, column=2, padx=8)
        ttk.Checkbutton(filters, text="Pokaż wildcard", variable=self.wildcard).grid(row=0, column=3, sticky="w")
        panel = ttk.Frame(box)
        panel.grid(row=3, column=0, sticky="nsew")
        panel.rowconfigure(0, weight=1)
        panel.columnconfigure(0, weight=1)
        self.table = ttk.Treeview(panel, columns=[c[0] for c in self.COLUMNS], show="headings")
        for key, heading, width in self.COLUMNS:
            self.table.heading(key, text=heading)
            self.table.column(key, width=width, minwidth=50, stretch=False,
                              anchor="center" if key in ("pid", "family", "protocol") else "w")
        sy = ttk.Scrollbar(panel, orient="vertical", command=self.table.yview)
        sx = ttk.Scrollbar(panel, orient="horizontal", command=self.table.xview)
        self.table.configure(yscrollcommand=sy.set, xscrollcommand=sx.set)
        self.table.tag_configure("loopback", background="#edf5ff", foreground="#172c42")
        self.table.tag_configure("wildcard", background="#fff4dc", foreground="#473915")
        self.table.grid(row=0, column=0, sticky="nsew")
        sy.grid(row=0, column=1, sticky="ns")
        sx.grid(row=1, column=0, sticky="ew")
        ttk.Label(box, textvariable=self.summary, font=("Segoe UI", 10, "bold")).grid(row=4, column=0, sticky="w", pady=(8, 2))
        ttk.Label(box, textvariable=self.status, wraplength=610).grid(row=5, column=0, sticky="w")
        ttk.Label(box, text="Wildcard (0.0.0.0 / ::): nasłuch nie jest ograniczony do localhost. "
                            "Migawka nie zawiera pakietów ani danych aplikacji; krótkie połączenia mogą zostać pominięte.",
                  wraplength=610).grid(row=6, column=0, sticky="w", pady=(6, 0))
        for var in (self.query, self.protocol, self.wildcard):
            var.trace_add("write", self.render)
        self.last_refresh = 0
        self.refresh()
        self.timer = self.window.after(150, self.poll)

    def refresh(self):
        if self.busy:
            return
        self.busy = True
        self.refresh_button.state(["disabled"])
        self.status.set("Odczyt połączeń…")

        def worker():
            try:
                self.result.put((loopback_diag.snapshot(), None))
            except Exception as exc:
                self.result.put((None, str(exc)))

        threading.Thread(target=worker, daemon=True).start()

    def poll(self):
        import time
        try:
            report, error = self.result.get_nowait()
        except queue.Empty:
            pass
        else:
            self.busy = False
            self.last_refresh = time.monotonic()
            self.refresh_button.state(["!disabled"])
            if error is not None:
                self.status.set("Błąd odczytu: " + error + " (ostatnia migawka pozostaje widoczna)")
                self.auto.set(False)
            else:
                self.report = report
                self.export_button.state(["!disabled"])
                self.status.set("Zaktualizowano: " + report["observed_at"])
                self.render()
        if self.auto.get() and not self.busy and time.monotonic() - self.last_refresh >= 3:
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

    def export(self):
        if self.report is None:
            return
        path = filedialog.asksaveasfilename(parent=self.window, defaultextension=".json",
                                            initialfile="localhost-snapshot.json",
                                            filetypes=[("JSON", "*.json")])
        if path:
            try:
                Path(path).write_text(json.dumps(self.report, ensure_ascii=False, indent=2), encoding="utf8")
                self.status.set("Zapisano pełną ostatnią migawkę: " + Path(path).name)
            except OSError as exc:
                messagebox.showerror("Eksport", str(exc), parent=self.window)

    def close(self):
        self.window.after_cancel(self.timer)
        self.window.destroy()
