"""Standalone local protocol test emulator, not a hardware authorization emulator."""
import os
import queue
import socket
import sys
import tempfile
import threading
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import artnet
import engine

VERSION = "1.7.5"


def create_demo(path):
    rec = engine.Recording(path, {"id": "USBMonitor-Lab", "name": "Synthetic PING test"}, 9600)
    try:
        rec.transmit(b"PING")
        rec.receive(b"PONG")
        rec.transmit(b"INFO")
        rec.receive(b"USBMonitor Lab")
    finally:
        rec.close()


def selftest():
    with tempfile.TemporaryDirectory() as root:
        path = Path(root) / "demo.jsonl"
        create_demo(path)
        clients = []
        def report(msg):
            if msg.startswith("Połącz klienta TCP z 127.0.0.1:"):
                sock = socket.create_connection(("127.0.0.1", int(msg.rsplit(":", 1)[1])), timeout=3)
                clients.append(sock)
                sock.sendall(b"PINGINFO")
        try:
            engine.replay(path, threading.Event(), report, interactive=True, connect_timeout=3)
            if len(clients) != 1:
                raise RuntimeError("TCP: brak klienta")
            with clients[0].makefile("rb") as stream:
                if stream.read() != b"PONGUSBMonitor Lab":
                    raise RuntimeError("TCP: niepoprawne RX")
        finally:
            for sock in clients:
                sock.close()
    artnet.selftest()
    return "PASS • TCP command/reply + Art-Net loopback"


class Emulator:
    def __init__(self, root):
        self.root = root
        root.title("USB Emulator " + VERSION)
        root.geometry("840x540")
        root.minsize(720, 440)
        self.stop_event = None
        self.closing = False
        self.messages = queue.Queue()
        self.path = tk.StringVar()
        self.state = tk.StringVar(value="STOPPED")
        area = ttk.Frame(root, padding=12)
        area.pack(fill="both", expand=True)
        ttk.Label(area, text="USB Emulator • lokalne testy protokołów",
                  font=("Segoe UI", 13, "bold")).pack(anchor="w")
        ttk.Label(area, text="Odtwarzanie własnych nagrań COM/TCP oraz izolowany test Art-Net. "
                             "Nie tworzy sprzętowego USB ani autoryzacji urządzeń.",
                  wraplength=780).pack(anchor="w", pady=6)
        files = ttk.Frame(area)
        files.pack(fill="x", pady=4)
        ttk.Entry(files, textvariable=self.path, state="readonly").pack(side="left", fill="x", expand=True)
        self.open_btn = ttk.Button(files, text="Wybierz JSONL", command=self.choose)
        self.open_btn.pack(side="left", padx=4)
        self.demo_btn = ttk.Button(files, text="Demo PING", command=self.demo)
        self.demo_btn.pack(side="left")
        options = ttk.Frame(area)
        options.pack(fill="x", pady=6)
        self.mode = ttk.Combobox(options, values=("TCP • polecenia", "TCP • RX", "COM • para wirtualna"),
                                 state="readonly", width=25)
        self.mode.current(0)
        self.mode.pack(side="left")
        ttk.Label(options, text="COM").pack(side="left", padx=6)
        self.port = ttk.Entry(options, width=9)
        self.port.pack(side="left")
        ttk.Label(options, text="Tempo ×").pack(side="left", padx=6)
        self.speed = ttk.Combobox(options, values=("0.25", "0.5", "1", "2", "4"), state="readonly", width=6)
        self.speed.current(2)
        self.speed.pack(side="left")
        controls = ttk.Frame(area)
        controls.pack(fill="x", pady=4)
        self.start_btn = ttk.Button(controls, text="Inicjuj", command=self.start)
        self.start_btn.pack(side="left", padx=3)
        ttk.Button(controls, text="Stop", command=self.stop).pack(side="left")
        self.test_btn = ttk.Button(controls, text="Test lokalny TCP + Art-Net", command=self.test)
        self.test_btn.pack(side="left", padx=4)
        ttk.Label(controls, textvariable=self.state, font=("Segoe UI", 10, "bold")).pack(side="right")
        self.log = tk.Text(area, height=14, wrap="word", state="disabled", font=("Consolas", 10))
        self.log.pack(fill="both", expand=True, pady=5)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(100, self.pump)
        self.temp = tempfile.TemporaryDirectory(prefix="usbmonitor-lab-")

    def note(self, message):
        self.log.config(state="normal")
        self.log.insert("end", str(message) + "\n")
        if int(self.log.index("end").split(".")[0]) > 500:
            self.log.delete("1.0", "51.0")
        self.log.see("end")
        self.log.config(state="disabled")

    def select(self, path):
        if not path:
            return
        try:
            summary, _, sizes = engine.inspect_session(Path(path))
        except Exception as error:
            self.note("ERROR • " + str(error))
            return
        self.path.set(str(path))
        self.note(summary)
        if not sizes["rx"]:
            self.note("Brak RX: wybierz nagranie komunikacyjne albo Demo PING.")

    def choose(self):
        self.select(filedialog.askopenfilename(parent=self.root, filetypes=[("Sesja JSONL", "*.jsonl")]))

    def demo(self):
        path = Path(self.temp.name) / "demo.jsonl"
        if not path.exists():
            create_demo(path)
        self.select(path)

    def launch(self, callback):
        if self.stop_event is not None:
            return
        signal = self.stop_event = threading.Event()
        for button in (self.start_btn, self.open_btn, self.demo_btn, self.test_btn):
            button.config(state="disabled")
        self.state.set("INITIALIZING")
        def run():
            try:
                result = callback(signal)
            except Exception as error:
                self.messages.put(("done", "ERROR • " + str(error)))
            else:
                self.messages.put(("done", "STOPPED" if signal.is_set() else result or "COMPLETE"))
        threading.Thread(target=run, daemon=True).start()

    def start(self):
        if not self.path.get():
            return self.note("Wybierz JSONL lub Demo PING.")
        path, mode, speed = Path(self.path.get()), self.mode.current(), float(self.speed.get())
        port = self.port.get().strip().upper()
        if mode == 2 and not port:
            return self.note("Podaj koniec istniejącej pary com0com.")
        def run(signal):
            def report(msg):
                self.messages.put(("event", msg))
            engine.replay(path, signal, report, tcp=mode != 2, interactive=mode == 0,
                          speed=speed, com=port if mode == 2 else None)
        self.launch(run)

    def test(self):
        self.launch(lambda _:selftest())

    def stop(self):
        if self.stop_event is not None:
            self.stop_event.set()
            self.state.set("STOPPING")

    def pump(self):
        for _ in range(100):
            try:
                kind, message = self.messages.get_nowait()
            except queue.Empty:
                break
            self.note(message)
            if kind == "done":
                self.stop_event = None
                self.state.set(message.split(" • ")[0])
                for button in (self.start_btn, self.open_btn, self.demo_btn, self.test_btn):
                    button.config(state="normal")
            elif message.startswith("Połącz klienta"):
                self.state.set("WAITING")
            elif message.startswith(("Klient TCP", "Symulator COM")):
                self.state.set("CONNECTED")
        if self.closing and self.stop_event is None:
            self.temp.cleanup()
            self.root.destroy()
        else:
            self.root.after(100, self.pump)

    def close(self):
        if self.closing:
            return
        self.closing = True
        self.stop()


def main():
    if sys.argv[1:] == ["--self-test"]:
        try:
            selftest()
        except Exception:
            import traceback
            base = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "USB_Monitor"
            base.mkdir(parents=True, exist_ok=True)
            (base / "emulator-test-error.txt").write_text(traceback.format_exc(), encoding="utf8")
            return 1
        return 0
    root = tk.Tk()
    Emulator(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
