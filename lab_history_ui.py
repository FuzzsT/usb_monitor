"""Review and export history of synthetic LAB test runs."""
from datetime import datetime
import tkinter as tk
from tkinter import filedialog, ttk

from lab_history import compare, summary


class HistoryWindow:
    COLUMNS = (
        ("run", "ID", 55), ("time", "Data / godzina", 155), ("name", "Scenariusz", 220),
        ("config", "Konfiguracja", 145), ("pass", "PASS", 65), ("fail", "FAIL", 65),
        ("total", "Kroki", 75), ("mean", "Śr. [ms]", 95), ("elapsed", "Czas [ms]", 105),
    )

    def __init__(self, parent, history, on_close):
        self.history = history
        self.on_close = on_close
        self.closed = False
        self.window = tk.Toplevel(parent)
        self.window.title("USB Emulator • Historia testów LAB")
        self.window.geometry("1050x570")
        self.window.minsize(700, 420)
        self.window.transient(parent.winfo_toplevel())
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.info = tk.StringVar(master=self.window)
        self.comparison = tk.StringVar(master=self.window, value="Zaznacz dwa przebiegi (Ctrl + klik), aby porównać.")
        self.status = tk.StringVar(master=self.window, value="")
        self.storage_status = tk.StringVar(master=self.window, value=history.status)
        self.autosave = tk.BooleanVar(master=self.window, value=history.enabled)
        box = ttk.Frame(self.window, padding=12)
        box.pack(fill="both", expand=True)
        box.columnconfigure(0, weight=1)
        box.rowconfigure(2, weight=1)
        ttk.Label(box, text="Historia przebiegów LAB", font=("Segoe UI", 15, "bold")).grid(row=0, column=0, sticky="w")
        toolbar = ttk.Frame(box)
        toolbar.grid(row=1, column=0, sticky="ew", pady=(8, 8))
        self.json_button = ttk.Button(toolbar, text="Eksport historii JSON", command=self.export_json)
        self.csv_button = ttk.Button(toolbar, text="Eksport kroków CSV", command=self.export_csv)
        self.json_button.grid(row=0, column=0, sticky="ew", padx=(0, 4), ipady=3)
        self.csv_button.grid(row=0, column=1, sticky="ew", padx=4, ipady=3)
        ttk.Button(toolbar, text="Kopiuj ścieżkę bazy", command=self.copy_path).grid(row=0, column=2, sticky="ew", padx=4, ipady=3)
        for col in range(3):
            toolbar.columnconfigure(col, weight=1, uniform="export")
        ttk.Checkbutton(toolbar, text="Zapis automatyczny LAB", variable=self.autosave,
                        command=self.toggle_autosave).grid(row=1, column=0, columnspan=3, sticky="w", pady=(5, 0))
        panel = ttk.Frame(box)
        panel.grid(row=2, column=0, sticky="nsew")
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(0, weight=1)
        self.table = ttk.Treeview(panel, style="Localhost.Treeview", columns=[c[0] for c in self.COLUMNS],
                                  show="headings", selectmode="extended")
        for key, label, width in self.COLUMNS:
            self.table.heading(key, text=label)
            self.table.column(key, width=width, minwidth=45, stretch=False)
        self.table.tag_configure("pass", background="#e4f5e7", foreground="#155c30")
        self.table.tag_configure("fail", background="#fbecec", foreground="#7b2e2e")
        self.table.tag_configure("partial", background="#fff4dc", foreground="#473915")
        sy = ttk.Scrollbar(panel, orient="vertical", command=self.table.yview)
        sx = ttk.Scrollbar(panel, orient="horizontal", command=self.table.xview)
        self.table.configure(yscrollcommand=sy.set, xscrollcommand=sx.set)
        self.table.grid(row=0, column=0, sticky="nsew")
        sy.grid(row=0, column=1, sticky="ns")
        sx.grid(row=1, column=0, sticky="ew")
        self.table.bind("<<TreeviewSelect>>", self.show_comparison)
        ttk.Label(box, textvariable=self.info, font=("Segoe UI", 10, "bold")).grid(row=3, column=0, sticky="w", pady=(8, 2))
        ttk.Label(box, textvariable=self.comparison, wraplength=650, justify="left").grid(row=4, column=0, sticky="w", pady=(4, 4))
        ttk.Label(box, textvariable=self.storage_status, wraplength=650).grid(row=5, column=0, sticky="w")
        ttk.Label(box, textvariable=self.status, wraplength=650).grid(row=6, column=0, sticky="w")
        self.refresh()

    def refresh(self):
        selection = self.table.selection()
        self.table.delete(*self.table.get_children())
        for run in reversed(self.history.items):
            s = summary(run)
            profile = run["scenario"]
            stamp = datetime.fromisoformat(run["recorded_at"]).astimezone().strftime("%d.%m.%Y %H:%M:%S")
            config = f"{profile['protocol']} {profile['family']} / {profile['delay_ms']} ms"
            tag = "pass" if run["success"] else "partial" if run["cancelled"] or run["completed"] < run["planned"] else "fail"
            self.table.insert("", "end", iid=str(run["run_id"]), tags=(tag,),
                              values=(run["run_id"], stamp, run["name"], config,
                                      s["passed"], s["failed"], f"{s['completed']}/{s['planned']}",
                                      s["mean_ms"] if s["mean_ms"] is not None else "—", s["elapsed_ms"]))
        kept = [iid for iid in selection if self.table.exists(iid)]
        if kept:
            self.table.selection_set(kept)
        self.info.set(f"Przebiegi: {len(self.history.items)} • pominięte najstarsze: {self.history.dropped}")
        self.autosave.set(self.history.enabled)
        self.storage_status.set(self.history.status)
        state = "normal" if self.history.items else "disabled"
        self.json_button.configure(state=state)
        self.csv_button.configure(state=state)
        self.show_comparison()

    def show_comparison(self, *_):
        selected = self.table.selection()
        if len(selected) != 2:
            self.comparison.set("Zaznacz dokładnie dwa przebiegi (Ctrl + klik), aby porównać.")
            return
        ids = sorted(int(i) for i in selected)
        records = {run["run_id"]: run for run in self.history.items}
        if not all(i in records for i in ids):
            return
        first, second = [records[i] for i in ids]
        result = compare(first, second)
        a, b = result["first"], result["second"]
        head = f"#{ids[0]} → #{ids[1]}: PASS {a['passed']}/{a['planned']} → {b['passed']}/{b['planned']}."
        if not result["comparable"]:
            reason = "różne kroki lub powtórzenia" if not result["same_steps"] else "niepełny przebieg"
            self.comparison.set(head + f" Bez porównania czasu ({reason}).")
            return
        note = " Ustawienia różnią się." if result["settings_changed"] else " Te same ustawienia."
        self.comparison.set(head + f" Średni czas: {a['mean_ms']} → {b['mean_ms']} ms "
                            f"(różnica {result['delta_mean_ms']:+.2f} ms)." + note)

    def copy_path(self):
        self.window.clipboard_clear()
        self.window.clipboard_append(str(self.history.path))
        self.status.set("Skopiowano ścieżkę lokalnej bazy.")

    def toggle_autosave(self):
        self.history.set_enabled(self.autosave.get())
        self.refresh()

    def export_json(self):
        self.export("json")

    def export_csv(self):
        self.export("csv")

    def export(self, ext):
        if not self.history.items:
            return
        path = filedialog.asksaveasfilename(parent=self.window, defaultextension="."+ext,
                                            initialfile="lab-history."+ext,
                                            filetypes=[(ext.upper(), "*."+ext)])
        if path:
            try:
                (self.history.export_json if ext == "json" else self.history.export_csv)(path)
                self.status.set("Zapisano historię " + ext.upper() + ".")
            except OSError as exc:
                self.status.set("Błąd zapisu: " + str(exc))

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.window.destroy()
        self.on_close()
