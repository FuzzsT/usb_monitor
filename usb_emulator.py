"""Portable recording player. No system hooks or driver installation."""
import json
import hashlib
import os
import queue
import re
import shutil
import sys
import tempfile
import threading
import time
import tkinter as tk
import uuid
import webbrowser
from dataclasses import dataclass, asdict, field
from pathlib import Path
from tkinter import ttk, filedialog, messagebox

import psutil
import engine
import video
from loopback_ui import LoopbackWindow

HOME = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "USB_Emulator"
EXE = Path(sys.executable)
BUNDLE = EXE.with_suffix(".profile.json")
MODES = ("Test SN / PING", "Kamera OBS", "TCP RX", "TCP TX → RX", "Oś czasu")


def valid_target(name):
    return isinstance(name, str) and bool(re.fullmatch(r'[^<>:"/\\\\|?*\x00-\x1f]+\.exe', name, re.IGNORECASE))


@dataclass
class Profile:
    serial: str = field(default_factory=lambda: "LAB-" + uuid.uuid4().hex[:12].upper())
    guid: str = field(default_factory=lambda: str(uuid.uuid4()))
    target: str = ""
    mode: str = MODES[0]
    source: str = ""
    delay: int = 500
    port: int = 38001
    sha256: str = ""

    def validate(self):
        if not re.fullmatch(r"[a-zA-Z0-9._-]{1,64}", self.serial):
            raise ValueError("S/N musi mieć 1–64 znaki ASCII (litery, cyfry, kropka, _ lub -).")
        if self.target and (not valid_target(self.target)):
            raise ValueError("Wpisz nazwę procesu, np. obs64.exe.")
        if self.mode not in MODES or not 0 <= self.delay <= 60000 or not 1024 <= self.port <= 65535:
            raise ValueError("Sprawdź tryb, opóźnienie (0–60000 ms) i port (1024–65535).")
        uuid.UUID(self.guid)

    def save(self, path):
        self.validate()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(uuid.uuid4().hex + ".tmp")
        try:
            tmp.write_text(json.dumps(asdict(self), ensure_ascii=False, indent=2), encoding="utf8")
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)

    @classmethod
    def load(cls, path):
        if not path.exists():
            cls().save(path)
        p = cls(**json.loads(path.read_text(encoding="utf-8-sig")))
        p.validate()
        return p


def source_info(data):
    d = data.get("device", data)
    sn = str(d.get("serial") or "").strip()
    parts = str(d.get("id", "")).split("\\")
    if not sn and len(parts) == 3 and parts[0].upper() == "USB" and parts[2] and "&" not in parts[2]:
        sn = parts[2] + " (ID)"
    return d.get("name") or "Urządzenie", sn or "—"


@dataclass
class Session:
    serial: str
    tx: int = 0
    rx: int = 0

    def request(self, cmd):
        if cmd not in ("PING", "SN"):
            raise ValueError(cmd)
        self.tx += 1
        self.rx += 1
        return "PONG" if cmd == "PING" else self.serial


def running(name):
    return not name or any((p.info["name"] or "").casefold() == name.casefold()
                           for p in psutil.process_iter(["name"], ad_value=None))


def target_for(path):
    side = path.with_suffix(path.suffix + ".target.json")
    if side.is_file():
        data = json.loads(side.read_text(encoding="utf-8-sig"))
        name = data.get("target", "") if isinstance(data, dict) else ""
        if valid_target(name):
            return name
        raise ValueError("Niepoprawna nazwa EXE w pliku powiązania.")
    return "obs64.exe" if path.suffix.lower() in (".avi", ".mp4", ".mkv") else ""


def recording_summary(path):
    summary, _, _ = engine.inspect_session(path, 0)
    return summary


def file_digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify_recording(path, expected):
    if expected and file_digest(path) != expected:
        raise ValueError("Nagranie niezgodne z SHA-256 pakietu.")


def check(p):
    p.validate()
    if p.mode == MODES[0]:
        return
    path = Path(p.source)
    if not path.is_file():
        raise ValueError("Wybierz nagranie.")
    verify_recording(path, p.sha256)
    if p.mode == MODES[1]:
        if path.suffix.lower() not in (".avi", ".mp4", ".mkv"):
            raise ValueError("Wybierz AVI, MP4 lub MKV.")
        cap = video.cv2.VideoCapture(str(path))
        try:
            if not cap.read()[0]:
                raise ValueError("Nie można odczytać obrazu.")
        finally:
            cap.release()
    else:
        if path.suffix.lower() != ".jsonl":
            raise ValueError("Wybierz nagranie JSONL z USB Monitor.")
        _, _, sizes = engine.inspect_session(path, 0)
        if p.mode in MODES[2:4] and not sizes["rx"]:
            raise ValueError("Brak RX. Dla samych zdarzeń wybierz oś czasu.")
        if p.mode == MODES[3] and not sizes["tx"]:
            raise ValueError("Brak TX. Wybierz TCP RX.")


def build(p, parent, executable):
    check(p)
    name = "Player_" + uuid.uuid4().hex[:8]
    dest = parent / name
    portable = Profile(**asdict(p))
    portable.source = ""
    portable.sha256 = ""
    with tempfile.TemporaryDirectory(dir=parent) as tmp:
        folder = Path(tmp)
        if p.mode != MODES[0]:
            portable.source = "recording" + Path(p.source).suffix.lower()
            shutil.copyfile(p.source, folder / portable.source)
            portable.sha256 = file_digest(folder / portable.source)
        shutil.copyfile(executable, folder / (name + ".exe"))
        portable.save(folder / (name + ".profile.json"))
        folder.rename(dest)
    return dest


def supervise(p, stop, log):
    check(p)
    while not stop.is_set():
        log("Czekam na " + (p.target or "start"))
        while not running(p.target):
            if stop.wait(1):
                return
        if stop.wait(p.delay / 1000):
            return
        if not running(p.target):
            continue
        cancel = threading.Event()
        errors = []

        def play():
            try:
                log(f"Start • {p.mode} • S/N {p.serial}")
                if p.mode == MODES[0]:
                    cancel.wait()
                elif p.mode == MODES[1]:
                    video.play(Path(p.source), cancel,
                               lambda frame, n: log(f"Klatka {n}") if n == 1 or n % 100 == 0 else None,
                               True, True)
                else:
                    engine.replay(Path(p.source), cancel, log, tcp=p.mode in MODES[2:4],
                                  interactive=p.mode == MODES[3], port=p.port)
            except Exception as exc:
                errors.append(exc)

        thread = threading.Thread(target=play, daemon=True)
        thread.start()
        try:
            while thread.is_alive() and not stop.wait(.5) and running(p.target):
                pass
        finally:
            cancel.set()
            thread.join()
        if errors and not stop.is_set() and running(p.target):
            raise errors[0]
        if not p.target or stop.is_set():
            return
        log("Koniec sesji • czekam na zamknięcie " + p.target)
        while running(p.target):
            if stop.wait(1):
                return


class App:
    def __init__(self, root, profile, portable):
        self.root = root
        self.profile = profile
        self.portable = portable
        self.autostart = portable
        self.messages = queue.Queue(2000)
        self.stop = threading.Event()
        self.busy = False
        self.ready = False
        self.again = False
        self.events = []
        self.loopback = None
        root.title("USB Emulator   /   Portable" if portable else "USB Emulator   /   Kreator")
        root.geometry("880x690")
        root.minsize(680, 620)
        box = ttk.Frame(root, padding=16)
        box.pack(fill="both", expand=True)
        box.columnconfigure(1, weight=1)
        self.vars = {}
        self.controls = []
        ttk.Label(box, text="USB Emulator", font=("Segoe UI", 16, "bold")).grid(
            row=0, columnspan=3, sticky="w", pady=(0, 12))
        for i, (key, title) in enumerate([("source","Nagranie"), ("mode","Wyjście"), ("target","Czekaj na EXE"),
                                          ("serial","S/N emulatora"), ("delay","Opóźnienie (ms)"), ("port","Port TCP lokalny")], 1):
            v = self.vars[key] = tk.StringVar(value=str(getattr(profile, key)))
            ttk.Label(box, text=title).grid(row=i, column=0, sticky="w", padx=5)
            widget = ttk.Combobox(box, values=MODES, textvariable=v, state="readonly") if key == "mode" else ttk.Entry(box, textvariable=v)
            widget.grid(row=i, column=1, sticky="ew", pady=3)
            self.controls.append(widget)
        for i, label, fn in [(1,"Wybierz…",self.choose), (2,"Pobierz OBS",self.install_obs),
                             (3,"Aplikacja…",self.target), (4,"Generuj",lambda: self.vars["serial"].set(Profile().serial))]:
            b = ttk.Button(box, text=label, command=fn)
            b.grid(row=i, column=2, sticky="ew", padx=5)
            self.controls.append(b)
        self.info = tk.StringVar()
        ttk.Label(box, textvariable=self.info, wraplength=640).grid(row=7, columnspan=3, sticky="w", pady=4)
        ttk.Label(box, text="Puste EXE = start od razu. Obraz OBS mogą odebrać także inne aplikacje.",
                  wraplength=640).grid(row=8, columnspan=3, sticky="w")
        bar = ttk.Frame(box)
        bar.grid(row=9, columnspan=3, sticky="ew", pady=8)
        for col in range(3):
            bar.columnconfigure(col, weight=1, uniform="buttons")
        for i, (label, fn) in enumerate([
                ("Start", self.start), ("Stop", self.halt), ("Połącz ponownie", self.restart),
                ("PING", lambda: self.ask("PING")), ("SN", lambda: self.ask("SN")),
                ("Diagnostyka localhost", self.open_loopback), ("Zapisz profil", self.save),
                ("Zbuduj EXE", self.package), ("Eksport logu", self.export)]):
            b = ttk.Button(bar, text=label, command=fn)
            b.grid(row=i // 3, column=i % 3, sticky="ew", padx=2, pady=2, ipady=3)
            if label in ("Zapisz profil", "Zbuduj EXE", "Start"):
                self.controls.append(b)
        self.status = tk.StringVar(value="Gotowy")
        ttk.Label(box, textvariable=self.status, wraplength=640).grid(row=10, columnspan=3, sticky="w")
        log_frame = ttk.LabelFrame(box, text="Dziennik zdarzeń", padding=4)
        log_frame.grid(row=11, columnspan=3, sticky="nsew", pady=6)
        log_frame.rowconfigure(0, weight=1)
        log_frame.columnconfigure(0, weight=1)
        self.logbox = tk.Text(log_frame, width=60, height=7, bg="#111c2c", fg="#e1eef2",
                              font=("Consolas", 10), state="disabled", wrap="word")
        scroll = ttk.Scrollbar(log_frame, orient="vertical", command=self.logbox.yview)
        self.logbox.configure(yscrollcommand=scroll.set)
        self.logbox.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        box.rowconfigure(11, weight=1)
        self.describe()
        root.after(100, self.tick)
        if portable:
            root.after(250, self.start)

    def open_loopback(self, storage_path=None):
        if self.loopback is not None and self.loopback.window.winfo_exists():
            self.loopback.window.lift()
            return
        self.loopback = LoopbackWindow(self.root, storage_path=storage_path)

    def describe(self):
        path = Path(self.vars["source"].get())
        self.info.set("")
        if path.suffix.lower() in (".json", ".jsonl"):
            try:
                with path.open(encoding="utf-8-sig") as f:
                    data = json.loads(f.readline()) if path.suffix.lower() == ".jsonl" else json.load(f)
                name, sn = source_info(data)
                self.info.set(f"{name}   •   S/N źródła: {sn}" + ("\n" + recording_summary(path) if path.suffix.lower() == ".jsonl" else ""))
            except Exception as exc:
                self.info.set(str(exc))

    def choose(self):
        path = filedialog.askopenfilename(filetypes=[("Nagrania i profil", "*.avi *.mp4 *.mkv *.jsonl *.json")])
        if path:
            self.vars["source"].set(path)
            ext = Path(path).suffix.lower()
            self.vars["mode"].set(MODES[4] if ext == ".jsonl" else MODES[0] if ext == ".json" else MODES[1])
            self.vars["target"].set("")
            try:
                self.vars["target"].set(target_for(Path(path)))
            except (OSError, ValueError) as exc:
                messagebox.showwarning("Wybierz aplikację ręcznie", str(exc))
            self.describe()

    def install_obs(self):
        import subprocess
        winget = shutil.which("winget.exe")
        if not winget:
            webbrowser.open("https://obsproject.com/download")
            return
        if messagebox.askyesno("OBS Studio", "Pobrać i zainstalować OBS Studio przez winget? Instalacja systemowa może wymagać uprawnień administratora."):
            def install():
                subprocess.run([winget, "install", "--id", "OBSProject.OBSStudio", "--exact",
                                "--source", "winget", "--interactive"], check=True,
                               creationflags=subprocess.CREATE_NEW_CONSOLE)
                self.messages.put("Gotowe • sprawdź OBS Virtual Camera")
            self.work(install)

    def target(self):
        path = filedialog.askopenfilename(filetypes=[("Program", "*.exe")])
        if path:
            self.vars["target"].set(Path(path).name)

    def save(self):
        try:
            values = {k:v.get().strip() for k,v in self.vars.items()}
            for k in ("delay","port"):
                values[k] = int(values[k])
            p = Profile(guid=self.profile.guid, sha256=self.profile.sha256 if self.portable else "", **values)
            p.validate()
            if not self.portable:
                p.save(HOME / "profile.json")
            else:
                stored = Profile(**asdict(p))
                if stored.source and Path(stored.source).parent == EXE.parent:
                    stored.source = Path(stored.source).name
                stored.save(BUNDLE)
            self.profile = p
            self.status.set("Zapisano profil")
            return p
        except Exception as exc:
            messagebox.showerror("Profil", str(exc))

    def work(self, fn):
        self.busy = True
        self.stop.clear()
        for w in self.controls:
            w.state(["disabled"])

        def worker():
            try:
                fn()
            except Exception as exc:
                self.messages.put("Błąd • " + str(exc))
            finally:
                self.messages.put(None)
        threading.Thread(target=worker, daemon=True).start()

    def start(self):
        if self.busy:
            return
        p = self.profile if self.portable else self.save()
        if self.portable and not self.autostart:
            p = self.save()
        self.autostart = False
        if p:
            self.session = Session(p.serial)
            self.ready = False
            self.work(lambda: supervise(p, self.stop, self.messages.put))

    def halt(self):
        self.again = False
        self.stop.set()

    def restart(self):
        if self.busy:
            self.again = True
            self.stop.set()
        else:
            self.start()

    def ask(self, cmd):
        if self.busy and not self.messages.full() and getattr(self,"ready",False) and self.profile.mode == MODES[0]:
            s = self.session
            self.messages.put_nowait(f"{cmd} → {s.request(cmd)}   TX {s.tx}   RX {s.rx}")

    def package(self):
        if not getattr(sys, "frozen", False):
            return messagebox.showinfo("EXE", "Uruchom USB_Emulator.exe z paczki Windows.")
        parent = filedialog.askdirectory()
        if parent and (p := self.save()):
            self.status.set("Buduję pakiet…")
            self.work(lambda: self.messages.put("Gotowe • " + str(build(p, Path(parent), EXE))))

    def export(self):
        path = filedialog.asksaveasfilename(defaultextension=".json")
        if path:
            Path(path).write_text(json.dumps(dict(profile=asdict(self.profile), log=self.events),
                                             ensure_ascii=False, indent=2), encoding="utf8")

    def tick(self):
        batch = []
        for _ in range(250):
            try:
                msg = self.messages.get_nowait()
            except queue.Empty:
                break
            if msg is None:
                self.busy = self.ready = False
                for w in self.controls:
                    w.state(["!disabled"])
                if not self.status.get().startswith(("Błąd", "Gotowe •")):
                    self.status.set("Zatrzymano")
                if self.again:
                    self.again = False
                    self.root.after_idle(self.start)
                break
            if msg.startswith(("Start •", "Czekam", "Koniec")):
                self.ready = msg.startswith("Start •")
            self.status.set(msg[:200])
            batch.append(time.strftime("%H:%M:%S  ") + msg)
        if batch:
            self.events = (self.events + batch)[-3000:]
            self.logbox.configure(state="normal")
            self.logbox.insert("end", "\n".join(batch) + "\n")
            self.logbox.delete("1.0", "end-1001lines")
            self.logbox.see("end")
            self.logbox.configure(state="disabled")
        self.root.after(70, self.tick)


def main():
    root = tk.Tk()
    if sys.argv[1:] == ["--self-test"]:
        import traceback
        try:
            root.withdraw()
            with tempfile.TemporaryDirectory() as tmp:
                folder = Path(tmp)
                p = Profile.load(folder / "profile.json")
                app = App(root, p, False)
                root.update()
                app.open_loopback(storage_path=folder / 'lab-history.sqlite3')
                root.update()
                assert app.loopback.window.winfo_exists()
                assert len(app.loopback.table['columns']) == 8
                assert len(app.loopback.tabs.tabs()) == 6
                deadline = time.monotonic() + 12
                while app.loopback.busy and time.monotonic() < deadline:
                    root.update()
                    time.sleep(.05)
                assert not app.loopback.busy
                ab = app.loopback.ab
                assert ab.b.instate(["disabled"])
                for slot in ("A", "B"):
                    assert app.loopback.refresh(slot)
                    assert not app.loopback.refresh(slot)
                    deadline = time.monotonic() + 12
                    while app.loopback.busy and time.monotonic() < deadline:
                        root.update()
                        time.sleep(.05)
                    assert not app.loopback.busy
                    assert ab.report()["baseline"] is not None
                assert ab.report()["complete"]
                assert ab.report()["after"] is not None
                assert len(ab.table["columns"]) == 7
                saved_ab = ab.report()
                ab.clear()
                ab.load_document(saved_ab)
                assert ab.report()["complete"] and ab.imported
                ab.view.set("Procesy")
                assert len(ab.table["columns"]) == 6
                ab.view.set("Porty lokalne")
                assert len(ab.table["columns"]) == 8
                ab.view.set("Szczegóły")
                assert len(ab.table["columns"]) == 7
                ab.clear()
                assert ab.report() is None
                assert ab.b.instate(["disabled"])
                observer = app.loopback.session
                observer.interval.set("1")
                assert observer.start()
                deadline = time.monotonic() + 18
                while (len(observer.model.samples) < 2 or app.loopback.busy) and time.monotonic() < deadline:
                    root.update()
                    time.sleep(.05)
                observer.marker_label.set('CI marker')
                assert observer.add_marker()
                observer.stop()
                assert len(observer.model.samples) >= 2
                assert all(row["status"] == "ok" for row in observer.model.samples)
                assert len(observer.timeline.get_children()) == len(observer.model.samples)
                assert not observer.report()["running"]
                assert observer.report()["markers"][0]["label"] == "CI marker"
                assert len(observer.marker_table.get_children()) == 1
                app.loopback.tabs.select(observer)
                observer.views.select(observer.graph_page)
                root.update()
                observer.metric.set("Zmiany")
                observer.render_graph()
                assert len(observer.canvas.find_all()) > 0
                observer.views.select(observer.marker_page)
                observer.marker_table.selection_set("1")
                observer.show_marker_sample()
                assert observer.views.select() == str(observer.timeline_page)
                observer.clear(confirm=False)
                assert observer.report() is None
                assert len(app.loopback.history_table['columns']) == 7
                assert len(app.loopback.probe_table['columns']) == 7
                app.loopback.start_probe()
                deadline = time.monotonic() + 12
                while app.loopback.probe_busy and time.monotonic() < deadline:
                    root.update()
                    time.sleep(.05)
                assert not app.loopback.probe_busy
                assert len(app.loopback.probes) == 4
                assert all(row["status"] == "pass" or
                           (row["family"] == "IPv6" and row["status"] == "unavailable")
                           for row in app.loopback.probes)
                assert len(app.loopback.probe_table.get_children()) == 4
                lab = app.loopback.lab
                lab.delay.set("0")
                lab.open_editor()
                assert lab.editor is not None
                editor = lab.editor
                assert len(editor.table.get_children()) == 8
                editor.command.set("PING")
                editor.command_changed()
                editor.add()
                assert len(editor.table.get_children()) == 9
                editor.move(-1)
                editor.duplicate()
                assert len(editor.table.get_children()) == 10
                editor.remove()
                assert len(editor.table.get_children()) == 9
                editor.name.set("CI edited demo")
                editor.apply()
                assert lab.editor is None
                assert lab.profile.name == "CI edited demo"
                assert len(lab.profile.steps) == 9
                lab.open_editor()
                editor = lab.editor
                editor.remove()
                editor.close()
                assert len(lab.profile.steps) == 9
                lab.restore_demo()
                lab.delay.set("0")
                lab.start()
                assert lab.server.running
                lab.scenario()
                deadline = time.monotonic() + 12
                while lab.busy and time.monotonic() < deadline:
                    root.update()
                    time.sleep(.05)
                assert not lab.busy
                state = lab.report()
                assert state["requests"] == 8 and state["errors"] == 1
                assert state["state"] == "IDLE" and state["sequence"] == 2
                assert len(lab.table.get_children()) == 8
                assert lab.scenario_result["success"]
                assert lab.scenario_result["passed"] == 8
                assert len(lab.results.get_children()) == 8
                assert state["scenario_result"]["planned"] == 8
                assert len(lab.history.items) == 1
                lab.scenario()
                deadline = time.monotonic() + 12
                while lab.busy and time.monotonic() < deadline:
                    root.update()
                    time.sleep(.05)
                assert not lab.busy
                assert len(lab.history.items) == 2
                lab.open_history()
                history_window = lab.history_window
                assert len(history_window.table.get_children()) == 2
                history_window.table.selection_set(("1", "2"))
                history_window.show_comparison()
                assert "Średni czas" in history_window.comparison.get()
                history_window.close()
                assert lab.history_window is None
                assert lab.history.enabled
                app.loopback.close()
                assert not lab.server.running
                app.open_loopback(storage_path=folder / 'lab-history.sqlite3')
                assert len(app.loopback.lab.history.items) == 2
                assert app.loopback.lab.history.enabled
                app.loopback.close()
                assert running(EXE.name)
                sample = folder / "test.avi"
                cv = video.cv2
                out = cv.VideoWriter(str(sample), cv.VideoWriter_fourcc(*"MJPG"), 20, (320,240))
                out.write(video.np.zeros((240,320,3), dtype="uint8"))
                out.release()
                p.source, p.mode = str(sample), MODES[1]
                built = build(p, folder, EXE)
                loaded = Profile.load(next(built.glob("*.profile.json")))
                assert loaded.serial == p.serial
                frames = []
                video.play(built / loaded.source, threading.Event(), lambda f,n: frames.append(n), False, False)
                assert frames == [1]
                import pyvirtualcam
                import subprocess
                subprocess.run([str(next(built.glob("*.exe"))), "--check-profile"], check=True, timeout=60)
            root.destroy()
            return 0
        except Exception:
            Path("emulator-error.txt").write_text(traceback.format_exc(), encoding="utf8")
            return 1
    try:
        portable = BUNDLE.is_file()
        profile = Profile.load(BUNDLE if portable else HOME / "profile.json")
        if portable and profile.source:
            profile.source = str(EXE.parent / profile.source)
        if sys.argv[1:] == ["--check-profile"]:
            assert portable
            check(profile)
            root.destroy()
            return 0
        app = App(root, profile, portable)
        root.mainloop()
        app.halt()
        return 0
    except Exception as exc:
        if not sys.argv[1:]:
            messagebox.showerror("USB Emulator", str(exc))
        return 1


if __name__ == "__main__":
    sys.exit(main())
