"""Visual editor for the bounded built-in LAB scenario format."""
import tkinter as tk
from tkinter import ttk

from lab_scenario import EXPECTED, MAX_STEPS, MAX_RUN_STEPS, ScenarioDraft
from lab_simulator import COMMANDS


class ScenarioEditor:
    def __init__(self, parent, profile, on_apply, on_close):
        self.draft = ScenarioDraft(profile)
        self.on_apply = on_apply
        self.on_close = on_close
        self.closed = False
        self.window = tk.Toplevel(parent)
        self.window.title("USB Emulator • Edytor scenariusza LAB")
        self.window.geometry("890x560")
        self.window.minsize(690, 460)
        self.window.transient(parent.winfo_toplevel())
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.name = tk.StringVar(master=self.window, value=profile.name)
        self.repeats = tk.StringVar(master=self.window, value=str(profile.repeats))
        self.command = tk.StringVar(master=self.window, value="PING")
        self.expected = tk.StringVar(master=self.window, value=EXPECTED["PING"][0])
        self.count = tk.StringVar(master=self.window)
        self.feedback = tk.StringVar(master=self.window, value="Zaznacz krok, aby go edytować.")
        box = ttk.Frame(self.window, padding=14)
        box.pack(fill="both", expand=True)
        box.columnconfigure(0, weight=1)
        box.rowconfigure(2, weight=1)
        ttk.Label(box, text="Edytor scenariusza", font=("Segoe UI", 15, "bold")).grid(row=0, column=0, sticky="w", pady=(0, 8))
        header = ttk.Frame(box)
        header.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        header.columnconfigure(1, weight=1)
        ttk.Label(header, text="Nazwa").grid(row=0, column=0, padx=(0, 5))
        ttk.Entry(header, textvariable=self.name).grid(row=0, column=1, sticky="ew", padx=(0, 10))
        ttk.Label(header, text="Powtórzenia").grid(row=0, column=2, padx=(0, 5))
        ttk.Spinbox(header, from_=1, to=5, width=5, textvariable=self.repeats).grid(row=0, column=3, sticky="ew")

        panel = ttk.Frame(box)
        panel.grid(row=2, column=0, sticky="nsew")
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(0, weight=1)
        self.table = ttk.Treeview(panel, style="Localhost.Treeview", columns=("number", "command", "expected"),
                                  show="headings", selectmode="browse")
        for key, label, width, stretch in (("number", "Krok", 65, False), ("command", "Komenda LAB", 135, False),
                                           ("expected", "Oczekiwana odpowiedź", 340, True)):
            self.table.heading(key, text=label)
            self.table.column(key, width=width, minwidth=60, stretch=stretch)
        sy = ttk.Scrollbar(panel, orient="vertical", command=self.table.yview)
        self.table.configure(yscrollcommand=sy.set)
        self.table.grid(row=0, column=0, sticky="nsew")
        sy.grid(row=0, column=1, sticky="ns")
        self.table.bind("<<TreeviewSelect>>", self.select_step)
        self.table.bind("<Double-1>", lambda _: self.expected_entry.focus_set())

        fields = ttk.Frame(box)
        fields.grid(row=3, column=0, sticky="ew", pady=(9, 6))
        fields.columnconfigure(3, weight=1)
        ttk.Label(fields, text="Komenda").grid(row=0, column=0, padx=(0, 5))
        combo = ttk.Combobox(fields, values=COMMANDS, textvariable=self.command, state="readonly", width=12)
        combo.grid(row=0, column=1, padx=(0, 10))
        combo.bind("<<ComboboxSelected>>", self.command_changed)
        ttk.Label(fields, text="Oczekiwana odpowiedź").grid(row=0, column=2, padx=(0, 5))
        self.expected_entry = ttk.Combobox(fields, textvariable=self.expected, values=EXPECTED["PING"], state="readonly")
        self.expected_entry.grid(row=0, column=3, sticky="ew")

        actions = ttk.Frame(box)
        actions.grid(row=4, column=0, sticky="ew", pady=(0, 8))
        for i in range(3):
            actions.columnconfigure(i, weight=1, uniform="edit")
        controls = (
            ("Dodaj za zaznaczonym", self.add), ("Zastosuj zmianę kroku", self.update),
            ("Duplikuj", self.duplicate), ("Przesuń w górę", lambda: self.move(-1)),
            ("Przesuń w dół", lambda: self.move(1)), ("Usuń", self.remove)
        )
        self.action_buttons = []
        for i, (title, fn) in enumerate(controls):
            btn = ttk.Button(actions, text=title, command=fn)
            btn.grid(row=i // 3, column=i % 3, sticky="ew", padx=2, pady=2, ipady=2)
            self.action_buttons.append(btn)
        ttk.Label(box, textvariable=self.count, font=("Segoe UI", 10, "bold")).grid(row=5, column=0, sticky="w")
        ttk.Label(box, textvariable=self.feedback, wraplength=620).grid(row=6, column=0, sticky="w", pady=(2, 5))
        footer = ttk.Frame(box)
        footer.grid(row=7, column=0, sticky="ew")
        footer.columnconfigure(0, weight=1)
        footer.columnconfigure(1, weight=1)
        ttk.Button(footer, text="Zastosuj scenariusz", command=self.apply).grid(row=0, column=0, sticky="ew", padx=(0, 4), ipady=3)
        ttk.Button(footer, text="Anuluj zmiany", command=self.close).grid(row=0, column=1, sticky="ew", padx=(4, 0), ipady=3)
        self.repeats.trace_add("write", self.update_count)
        self.render(0)

    def selected(self):
        selection = self.table.selection()
        return int(selection[0]) if selection else None

    def command_changed(self, *_):
        command = self.command.get()
        values = EXPECTED[command]
        self.expected_entry.configure(values=values, state="normal" if command == "NEXT" else "readonly")
        self.expected.set(values[0])

    def select_step(self, *_):
        index = self.selected()
        if index is not None and 0 <= index < len(self.draft.steps):
            step = self.draft.steps[index]
            self.command.set(step.command)
            self.command_changed()
            self.expected.set(step.expected)
        self.update_controls()

    def update_controls(self):
        index = self.selected()
        count = len(self.draft.steps)
        enabled = (count < MAX_STEPS, index is not None, index is not None and count < MAX_STEPS,
                   index is not None and index > 0, index is not None and index < count-1, index is not None)
        for button, active in zip(self.action_buttons, enabled):
            button.configure(state="normal" if active else "disabled")

    def update_count(self, *_):
        try:
            repeats = int(self.repeats.get())
            planned = str(len(self.draft.steps)*repeats) if 1 <= repeats <= 5 else "—"
        except ValueError:
            planned = "—"
        self.count.set(f"Kroki {len(self.draft.steps)} / {MAX_STEPS}  •  Planowane operacje {planned} / {MAX_RUN_STEPS}")

    def render(self, index=None):
        self.table.delete(*self.table.get_children())
        for i, step in enumerate(self.draft.steps):
            self.table.insert("", "end", iid=str(i), values=(i+1, step.command, step.expected))
        if index is not None and 0 <= index < len(self.draft.steps):
            self.table.selection_set(str(index))
            self.table.focus(str(index))
            self.table.see(str(index))
        self.select_step()
        self.update_count()

    def perform(self, fn, success):
        try:
            position = fn()
            self.render(position)
            self.feedback.set(success)
        except ValueError as exc:
            self.feedback.set(str(exc))

    def add(self):
        self.perform(lambda: self.draft.add(self.command.get(), self.expected.get(), self.selected()),
                     "Dodano krok.")

    def update(self):
        self.perform(lambda: self.draft.update(self.selected(), self.command.get(), self.expected.get()),
                     "Zaktualizowano krok.")

    def duplicate(self):
        self.perform(lambda: self.draft.duplicate(self.selected()), "Powielono krok.")

    def remove(self):
        self.perform(lambda: self.draft.remove(self.selected()), "Usunięto krok.")

    def move(self, direction):
        self.perform(lambda: self.draft.move(self.selected(), direction), "Zmieniono kolejność.")

    def apply(self):
        try:
            profile = self.draft.apply(self.name.get(), int(self.repeats.get()))
        except ValueError as exc:
            self.feedback.set(str(exc))
            return
        self.on_apply(profile)
        self.close()

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.window.destroy()
        self.on_close()
