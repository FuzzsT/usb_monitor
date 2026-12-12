import os
import shutil
import queue
import struct
import subprocess
import threading
import time
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import ttk, messagebox

import cv2
import numpy as np

HELPER = Path(__file__).with_name("camera.exe")
FPS = 20


def cameras():
    result = subprocess.run([str(HELPER), "--list"], capture_output=True, timeout=10,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode:
        raise RuntimeError(result.stderr.decode("utf8", "replace"))
    return [line.split("\t", 1) for line in result.stdout.decode("utf8").splitlines() if "\t" in line]


def identity(link):
    return link.lower().removeprefix("\\\\?\\").split("#{")[0].replace("#", "\\")


def record(link, path, stop, preview):
    writer = None
    count = 0
    last = time.monotonic()
    timed_out = threading.Event()
    finished = threading.Event()
    with subprocess.Popen([str(HELPER), link], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          creationflags=subprocess.CREATE_NO_WINDOW) as proc:
        def watchdog():
            while not finished.wait(.1):
                if stop.is_set() or time.monotonic()-last > (4 if count else 15):
                    if not stop.is_set():
                        timed_out.set()
                    proc.kill()
                    return
        watcher = threading.Thread(target=watchdog, daemon=True)
        watcher.start()
        try:
            while not stop.is_set():
                header = proc.stdout.read(8)
                if len(header) != 8:
                    break
                w, h = struct.unpack("<II", header)
                if not 0 < w <= 8192 or not 0 < h <= 8192:
                    raise ValueError("Nieprawidłowy rozmiar klatki")
                raw = proc.stdout.read(w*h*4)
                if len(raw) != w*h*4:
                    break
                last = time.monotonic()
                frame = cv2.cvtColor(np.frombuffer(raw, np.uint8).reshape(h,w,4), cv2.COLOR_BGRA2BGR)
                if writer is None:
                    scale = min(1, 1280/w, 720/h)
                    size = (max(2, int(w*scale)//2*2), max(2, int(h*scale)//2*2))
                    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), FPS, size)
                    if not writer.isOpened():
                        raise OSError("Nie można utworzyć pliku AVI")
                    start = last
                target = int((last-start)*FPS)+1
                if count >= target:
                    continue
                if (w,h) != size:
                    frame = cv2.resize(frame, size, interpolation=cv2.INTER_AREA)
                if count == 0 or count//FPS != target//FPS:
                    if shutil.disk_usage(path.parent).free < 256*1024*1024:
                        raise OSError("Pozostało mniej niż 256 MB wolnego miejsca. Przerwano nagrywanie.")
                while count < target:
                    writer.write(frame)
                    count += 1
                preview(frame, count)
        finally:
            finished.set()
            watcher.join()
            if proc.poll() is None:
                proc.kill()
            proc.wait()
            if writer is not None:
                writer.release()
        error = proc.stderr.read().decode("utf8","replace").strip()
    if not count:
        path.unlink(missing_ok=True)
        raise RuntimeError("Brak klatek. Sprawdź dostęp do kamery w Windows i zamknij inne aplikacje kamery. " + error)
    check = cv2.VideoCapture(str(path))
    try:
        if not check.read()[0]:
            raise RuntimeError("Nie można odczytać zapisanego AVI. Sprawdź wolne miejsce.")
    finally:
        check.release()
    reason = "brak kolejnych klatek" if timed_out.is_set() else error
    return count, reason


def play(path, stop, preview, loop, virtual):
    cap = cv2.VideoCapture(str(path))
    output = None
    try:
        fps = cap.get(cv2.CAP_PROP_FPS) or FPS
        while not stop.is_set():
            start = time.monotonic()
            count = 0
            while not stop.is_set():
                ok, frame = cap.read()
                if not ok:
                    break
                if virtual:
                    if output is None:
                        import pyvirtualcam
                        output = pyvirtualcam.Camera(width=frame.shape[1], height=frame.shape[0],
                                                     fps=fps, backend="obs")
                    output.send(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
                count += 1
                preview(frame, count)
                stop.wait(max(0, start+count/fps-time.monotonic()))
            if stop.is_set():
                break
            if not count:
                raise RuntimeError("Brak obrazu w pliku AVI")
            if not loop:
                break
            cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
    finally:
        cap.release()
        if output is not None:
            output.close()


class Video:
    def __init__(self, app, book, folder):
        self.app, self.book, self.folder = app, book, folder
        folder.mkdir(parents=True, exist_ok=True)
        self.page = page = ttk.Frame(book, padding=8)
        book.add(page, text="   Kamera • Wideo   ")
        self.busy = self.closing = self.scanning = False
        self.stop_event = threading.Event()
        self.frames = queue.Queue(maxsize=1)
        self.sources = []
        self.auto = tk.BooleanVar(value=True)
        self.loop = tk.BooleanVar(value=True)
        self.status = tk.StringVar(value="Odśwież kamery i wybierz źródło obrazu")
        bar = ttk.Frame(page)
        bar.pack(fill="x")
        self.combo = ttk.Combobox(bar, state="readonly", width=33)
        self.combo.pack(side="left", fill="x", expand=True)
        for label, fn in [("Odśwież kamery", self.scan), ("● Nagraj obraz", self.start),
                          ("■ Stop", self.stop)]:
            ttk.Button(bar, text=label, command=fn).pack(side="left", padx=3)
        opts = ttk.Frame(page)
        opts.pack(fill="x", pady=5)
        ttk.Checkbutton(opts, text="Odtwórz po utracie sygnału", variable=self.auto).pack(side="left")
        ttk.Checkbutton(opts, text="Pętla", variable=self.loop).pack(side="left", padx=8)
        ttk.Button(opts, text="Odtwórz", command=self.watch).pack(side="left")
        ttk.Button(opts, text="Wyślij do OBS Virtual Camera…", command=lambda: self.watch(True)).pack(side="left", padx=4)
        ttk.Button(opts, text="Folder AVI", command=lambda: os.startfile(folder)).pack(side="right")
        ttk.Label(page, textvariable=self.status, wraplength=800).pack(fill="x")
        self.listbox = tk.Listbox(page, width=31, exportselection=False, height=6)
        self.listbox.pack(side="right", fill="y")
        self.listbox.bind("<Double-1>", lambda _: self.watch())
        self.screen = tk.Label(page, bg="#101c29", fg="white", text="Podgląd obrazu", width=1, height=1)
        self.screen.pack(fill="both", expand=True)
        self.refresh()
        self.tick()

    def refresh(self):
        self.paths = sorted(self.folder.glob("*.avi"), reverse=True)
        self.listbox.delete(0, "end")
        for path in self.paths:
            self.listbox.insert("end", path.stem)
        if self.paths:
            self.listbox.selection_set(0)

    def scan(self, device=None):
        self.book.select(self.page)
        if self.busy or self.scanning:
            return
        self.scanning = True
        self.status.set("Wyszukiwanie kamer…")
        self.combo.set("")
        self.combo["values"] = ()
        self.sources = []
        def done(sources):
            self.scanning = False
            self.sources = sources
            self.combo["values"] = [f"{i+1}. {name}" for i,(name,_) in enumerate(sources)]
            matches = [i for i,(_,link) in enumerate(sources)
                       if device and identity(link) == device["id"].lower()]
            if len(matches)==1 or (not device and len(sources)==1):
                self.combo.current(matches[0] if matches else 0)
            self.status.set("Sprawdź źródło i kliknij Nagraj obraz" if sources else "Nie znaleziono kamer")
        def failed(err):
            self.scanning = False
            self.status.set("Błąd wyszukiwania • " + err)
        self.app.worker(cameras, done, failed)

    def preview(self, frame, count):
        if self.frames.empty():
            h,w = frame.shape[:2]
            scale = min(640/w, 320/h)
            image = cv2.resize(frame, (max(1,int(w*scale)), max(1,int(h*scale))))
            self.frames.put_nowait((cv2.imencode(".ppm", image)[1].tobytes(), count))

    def tick(self):
        if not self.frames.empty():
            data, count = self.frames.get_nowait()
            self.image = tk.PhotoImage(data=data, format="PPM")
            self.screen.config(image=self.image)
            if self.busy:
                self.status.set(f"{self.mode}   •   klatka {count}   •   {self.path.name}")
        self.page.after(45, self.tick)

    def launch(self, mode, path, fn, recording=False):
        self.mode, self.path, self.busy = mode, path, True
        self.stop_event = threading.Event()
        self.status.set(mode + " • uruchamianie…")
        self.app.state.set(mode + " • Kamera")
        self.screen.config(image="", text="Oczekiwanie na obraz…")
        if not self.frames.empty():
            self.frames.get_nowait()
        def finish(result=None, error=None):
            self.busy = False
            self.app.state.set("Gotowy")
            if self.closing:
                self.app.root.destroy()
                return
            if error:
                self.refresh()
                self.status.set(error)
                self.app.note(error)
                return
            if recording:
                self.refresh()
                self.status.set(f"Zapisano {result[0]} klatek • {path.name}")
                self.app.note(f"AVI • {path}  {result[1]}")
                if not self.stop_event.is_set() and self.auto.get():
                    self.watch(path=path)
            else:
                self.status.set("Zakończono odtwarzanie")
        self.app.worker(fn, finish, lambda err: finish(error=err))

    def available(self):
        if self.busy or self.app.rec or self.app.play:
            self.app.note("Najpierw zatrzymaj aktywną sesję.")
            return False
        return True

    def start(self):
        if not self.available():
            return
        idx = self.combo.current()
        if idx < 0:
            return self.scan()
        link = self.sources[idx][1]
        path = self.folder / (datetime.now().strftime("%Y%m%d-%H%M%S-%f")+".avi")
        self.launch("REC • obraz", path, lambda: record(link, path, self.stop_event, self.preview), True)

    def watch(self, virtual=False, path=None):
        if not self.available():
            return
        if not path:
            if not self.listbox.curselection():
                return self.status.set("Wybierz zapisane nagranie AVI")
            path = self.paths[self.listbox.curselection()[0]]
        if virtual and not messagebox.askyesno("OBS Virtual Camera", "Udostępnić nagranie aplikacjom korzystającym z OBS Virtual Camera? Wymagana instalacja OBS i wolne wyjście kamery.", default="no"):
            return
        loop = self.loop.get()
        self.launch("OBS • nagranie" if virtual else "Odtwarzanie", path,
                    lambda: play(path, self.stop_event, self.preview, loop, virtual))

    def stop(self):
        self.stop_event.set()


def packaged_test(root):
    """Check that the frozen app can capture, encode, display and decode locally."""
    import tempfile
    import pyvirtualcam
    from types import SimpleNamespace
    root.withdraw()
    with tempfile.TemporaryDirectory() as directory:
        folder = Path(directory)
        book = ttk.Notebook(root)
        panel = Video(SimpleNamespace(), book, folder)
        stop = threading.Event()
        path = folder / "self-test.avi"
        count, _ = record("--test", path, stop, panel.preview)
        panel.tick()
        if count < 2 or panel.image.width() < 1:
            raise RuntimeError("Brak obrazu")
        samples = []
        play(path, stop, lambda f,n: samples.append(int(f[0,0,2])), False, False)
        if len(samples) != count or samples[-1] <= samples[0]:
            raise RuntimeError("Błąd odczytu nagrania")
        root.destroy()
