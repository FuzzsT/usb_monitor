import ctypes
from flux import Flux
import hashlib
import os
import struct
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox

EXE = Path(__file__).with_name("floppy.exe")
HEADER = struct.Struct("<5I")


def explain(error):
    s = error.decode("utf8","replace").strip()
    code = s.split()[-1] if s else ""
    reason = {"5":"Odmowa dostępu. Sprawdź uprawnienia administratora.",
              "21":"Napęd niegotowy. Włóż dyskietkę.",
              "23":"Błąd CRC nośnika.", "27":"Sektor poza zakresem lub nieodnaleziony.",
              "32":"Napęd jest zajęty.", "1112":"Brak nośnika.",
              "1167":"Napęd odłączono. Odśwież listę."}.get(code)
    if not reason and code.isdigit():
        reason = ctypes.FormatError(int(code))
    return (s or "Błąd odczytu") + " • " + (reason or "Sprawdź napęd.")


def drives():
    result = subprocess.run([str(EXE),"list"],capture_output=True,timeout=15,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode:
        raise OSError(explain(result.stderr))
    return sorted(set(result.stdout.decode("utf8").splitlines()))


def read(drive, op, lba, stop):
    with subprocess.Popen([str(EXE),op,drive,str(lba)], stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW) as p:
        end = time.monotonic() + (300 if op=="image" else 45)
        while True:
            if stop.is_set() or time.monotonic()>=end:
                p.kill()
                p.communicate()
                raise RuntimeError("Anulowano odczyt" if stop.is_set() else "Przekroczono czas odczytu")
            try:
                raw, err = p.communicate(timeout=.25)
                break
            except subprocess.TimeoutExpired:
                continue
        if p.returncode:
            raise OSError(explain(err))
        return raw


def decode(raw, op):
    if len(raw)<HEADER.size:
        raise ValueError("Brak geometrii nośnika")
    c,h,s,b,media = HEADER.unpack_from(raw)
    total = c*h*s
    if not min(c,h,s)>0 or b not in (128,256,512,1024,2048,4096) or total*b>64*1024*1024:
        raise ValueError("Nieprawidłowa geometria")
    data = raw[HEADER.size:]
    if len(data)!={"info":0,"sector":b,"image":total*b}[op]:
        raise ValueError("Niepełny odczyt. Nie zapisano obrazu.")
    description = (f"{c} cylindrów × {h} głowic × {s} sektorów × {b} B = {total*b:,} B\n"
                   f"LBA 0–{total-1}   •   MEDIA_TYPE {media}")
    return description, data


def write_image(raw,folder):
    summary, data = decode(raw,"image")
    digest = hashlib.sha256(data).hexdigest()
    folder.mkdir(exist_ok=True,parents=True)
    name = datetime.now().strftime("floppy-%Y%m%d-%H%M%S-%f")
    path = folder / (name+".img")
    temp = path.with_suffix(".partial")
    try:
        with temp.open("xb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if hashlib.sha256(temp.read_bytes()).hexdigest()!=digest:
            raise IOError("Niezgodność sumy kontrolnej pliku")
        temp.rename(path)
    finally:
        temp.unlink(missing_ok=True)
    path.with_suffix(".sha256").write_text(f"{digest}  {path.name}\n",encoding="ascii")
    return f"{summary}\n{path}\nSHA-256  {digest}"


def sector_view(data):
    lines=[]
    for offset in range(0,len(data),16):
        row=data[offset:offset+16]
        chars="".join(chr(b) if 32<=b<=126 else "." for b in row)
        lines.append(f"{offset:04X}   {row.hex(' '):47}   {chars}")
    return "\n".join(lines)


def printers():
    import win32print as wp
    queues = wp.EnumPrinters(wp.PRINTER_ENUM_LOCAL | wp.PRINTER_ENUM_CONNECTIONS,None,2)
    result=[]
    for q in sorted(queues,key=lambda item:item["pPrinterName"].casefold()):
        result.append(f"{q['pPrinterName']}\n  Sterownik: {q.get('pDriverName')}   Port: {q.get('pPortName')}   Zadania: {q.get('cJobs')}   Status: 0x{q.get('Status',0):X}")
    return "\n\n".join(result) or "Brak zainstalowanych kolejek w buforze wydruku."


class Drives:
    def __init__(self,app,book,root):
        self.app, self.root, self.book = app,root,book
        self.folder = root/"images"
        self.busy=False
        self.page = page = ttk.Frame(book,padding=8)
        book.add(page,text="  Dyskietki • Drukarki  ")
        row = ttk.Frame(page)
        row.pack(fill="x")
        ttk.Button(row,text="Odśwież napędy",command=self.refresh).pack(side="left")
        self.combo=ttk.Combobox(row,state="readonly")
        self.combo.pack(side="left",expand=True,fill="x",padx=5)
        ttk.Button(row,text="Kolejki drukarek",command=lambda:self.run(printers,"Pobieranie listy drukarek…")).pack(side="right")
        bar=ttk.Frame(page)
        bar.pack(fill="x",pady=6)
        ttk.Button(bar,text="Geometria",command=lambda:self.start("info")).pack(side="left")
        ttk.Label(bar,text="LBA").pack(side="left",padx=4)
        self.lba=ttk.Entry(bar,width=8)
        self.lba.pack(side="left")
        self.lba.insert(0,"0")
        for label, fn in [("Odczytaj sektor",lambda:self.start("sector")),
                          ("Utwórz IMG",lambda:self.start("image")),("Anuluj odczyt",self.cancel),
                          ("Folder IMG",self.browse)]:
            ttk.Button(bar,text=label,command=fn).pack(side="left",padx=3)
        self.flux=Flux(self,page)
        self.view=tk.Text(page,height=6,bg="#10243a",fg="#dbebfa",font=("Consolas",10))
        scroll=ttk.Scrollbar(page,command=self.view.yview)
        scroll.pack(side="right",fill="y")
        self.view.config(yscrollcommand=scroll.set)
        self.view.pack(fill="both",expand=True)
        self.show("Kontroler strumienia • kliknij Greaseweazle, potem Info GW.\nNapęd Windows • kliknij Odśwież napędy.\nDyskietki • tylko odczyt. Ten sam napęd może mieć literę i ścieżkę interfejsu.")

    def show(self,text):
        self.view.config(state="normal")
        self.view.delete("1.0","end")
        self.view.insert("end",text)
        self.view.config(state="disabled")

    def browse(self):
        self.folder.mkdir(exist_ok=True)
        os.startfile(self.folder)

    def cancel(self):
        if self.busy and self.signal:
            self.signal.set()

    def run(self,fn,msg,ready=None,signal=None):
        if self.busy:
            return
        self.signal=signal
        self.busy=True
        self.show(msg)
        def done(result):
            self.busy=False
            (ready or self.show)(result)
        def error(reason):
            self.busy=False
            self.show(reason)
        self.app.worker(fn,done,error)

    def refresh(self):
        if self.busy:
            return
        self.combo.set("")
        self.combo["values"]=()
        def ready(items):
            self.combo["values"]=items
            if items:
                self.combo.current(0)
                self.show("Wybierz napęd i włóż nośnik. Nie wyjmuj go podczas odczytu.\n"+"\n".join(items))
            else:
                self.show("Windows nie udostępnia interfejsu stacji dyskietek. Sprawdź klasę FloppyDisk i kontroler FDC. Sam kontroler nie jest napędem.")
        self.run(drives,"Szukanie napędów…",ready)

    def start(self,op):
        if self.busy:
            return
        drive=self.combo.get()
        if not drive:
            return self.refresh()
        try:
            lba=int(self.lba.get()) if op=="sector" else 0
            if not 0<=lba<=524287:
                raise ValueError()
        except ValueError:
            return self.show("Podaj poprawny numer sektora LBA.")
        if op=="image" and not messagebox.askyesno("Obraz dyskietki",f"Odczytać cały nośnik z {drive} do pliku IMG? Obraz może zawierać także dane usuniętych plików.",default="no"):
            return
        stop=threading.Event()
        def work():
            raw=read(drive,op,lba,stop)
            if stop.is_set():
                raise RuntimeError("Anulowano")
            if op=="image":
                return write_image(raw,self.folder)
            text,data=decode(raw,op)
            return text+(f"\nLBA {lba}\n"+sector_view(data) if data else "")
        self.run(work,"Odczyt • "+drive,signal=stop)
