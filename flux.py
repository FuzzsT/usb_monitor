"""Greaseweazle raw flux capture and offline SCP checks."""
import hashlib
import os
import re
import struct
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path
from tkinter import ttk, filedialog, messagebox
from serial.tools import list_ports

PROFILES = {
    "Test • C0 H0":("c=0:h=0",1),
    "80 cylindrów • 2 strony":("c=0-79:h=0-1",160),
    "80 cylindrów • 1 strona":("c=0-79:h=0",80),
    "40 cylindrów • 2 strony":("c=0-39:h=0-1",80),
    "40 cylindrów • 1 strona":("c=0-39:h=0",40),
    "40 w napędzie 80 • krok 2":("c=0-39:h=0-1:step=2",80)
}
DRIVES = ("A","B","0","1","2","3")
FORMATS = ("ibm.1440","ibm.720","ibm.360","ibm.1200")


def ports():
    result = {}
    for p in list_ports.comports():
        text = f"{p.product} {p.description}".lower()
        if (p.vid,p.pid)==(0x1209,0x4d69) or "greaseweazle" in text or "gw-compat" in text:
            result[p.device] = (p.vid,p.pid,p.serial_number,p.location,p.description)
    return result


def launch(args, stop, seconds=480):
    helper = Path(__file__).with_name("gw.exe")
    cmd = [str(helper)] if helper.is_file() else [sys.executable,str(helper.with_name("gw_bridge.py"))]
    env = dict(os.environ,PYINSTALLER_RESET_ENVIRONMENT="1",PYTHONIOENCODING="utf-8")
    with subprocess.Popen(cmd+args,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                          creationflags=subprocess.CREATE_NO_WINDOW,env=env) as p:
        deadline=time.monotonic()+seconds
        while True:
            if stop.is_set() or time.monotonic()>deadline:
                # The worker is an isolated onefile host with its own child process.
                subprocess.run(["taskkill.exe","/PID",str(p.pid),"/T","/F"],
                               capture_output=True,creationflags=subprocess.CREATE_NO_WINDOW,timeout=10)
                if p.poll() is None:
                    p.kill()
                raise RuntimeError("Przerwano odczyt. Sprawdź stan kontrolera przed następną próbą.")
            try:
                raw,_=p.communicate(timeout=.3)
                break
            except subprocess.TimeoutExpired:
                continue
        log = raw.decode("utf8","replace").replace("\r","\n").strip()
        if p.returncode or "Command Failed:" in log or "FATAL ERROR" in log:
            raise OSError(log[-2400:] or f"Greaseweazle • kod {p.returncode}")
        return log


def check_scp(path, expected=None, revs=None):
    if path.stat().st_size>512*1024*1024:
        raise ValueError("Obraz przekracza limit analizy 512 MiB.")
    raw=path.read_bytes()
    if len(raw)<688 or raw[:3]!=b"SCP" or raw[5]==0 or raw[7]>=168 or raw[10] not in (0,16):
        raise ValueError("Nieobsługiwany lub pusty obraz SCP.")
    if struct.unpack_from("<I",raw,12)[0] != (sum(raw[16:]) & 0xffffffff):
        raise ValueError("Błędna suma kontrolna SCP.")
    if revs and raw[5]!=revs:
        raise ValueError("Niepełna liczba obrotów.")
    count=0
    for track in range(raw[7]+1):
        offset=struct.unpack_from("<I",raw,16+4*track)[0]
        if not offset:
            continue
        if offset<688 or raw[offset:offset+4]!=b"TRK"+bytes([track]) or offset+4+12*raw[5]>len(raw):
            raise ValueError(f"Błąd nagłówka ścieżki {track}.")
        count+=1
        for rev in range(raw[5]):
            ticks, words, start=struct.unpack_from("<III",raw,offset+4+12*rev)
            if not ticks or start<4+12*raw[5] or offset+start+words*2>len(raw):
                raise ValueError(f"Błąd danych ścieżki {track}, obrót {rev+1}.")
    if not count or (expected and count!=expected):
        raise ValueError(f"Odczytano {count} ścieżek • oczekiwano {expected or 'co najmniej jednej'}.")
    return f"SCP • ścieżki {count} • obroty {raw[5]} • suma SCP OK\nSHA-256 {hashlib.sha256(raw).hexdigest()}"


def capture(folder, port, identity, drive, profile, revs, stop, probe=False):
    if not re.fullmatch("COM[0-9]+",port) or not identity or ports().get(port)!=identity:
        raise ValueError("Zmieniono kontroler. Wykryj go ponownie.")
    if probe:
        return launch(["probe",port],stop,30)
    if drive not in DRIVES or profile not in PROFILES or revs not in (1,2,3,5):
        raise ValueError("Niepoprawne parametry napędu")
    tracks, count = PROFILES[profile]
    folder.mkdir(exist_ok=True,parents=True)
    name = datetime.now().strftime("GW-%Y%m%d-%H%M%S-%f")
    output = folder / (name+".scp")
    temp = folder / (name+".partial.scp")
    log = launch(["read","--device",port,"--drive",drive,"--tracks",tracks,
                  "--revs",str(revs),str(temp)],stop)
    output.with_suffix(".log").write_text(log,encoding="utf8")
    summary = check_scp(temp,count,revs)
    temp.rename(output)
    output.with_suffix(".txt").write_text(f"{port} • {drive} • {tracks}\n{summary}",encoding="utf8")
    return f"{output}\n{summary}\n{log[-900:]}"


def convert(src, folder, fmt, stop):
    if fmt not in FORMATS:
        raise ValueError("Nieobsługiwany format")
    check_scp(src)
    folder.mkdir(exist_ok=True,parents=True)
    out = folder / datetime.now().strftime("decoded-%Y%m%d-%H%M%S-%f.img")
    temp = out.with_suffix(".partial.img")
    log=launch(["convert","--format",fmt,str(src),str(temp)],stop)
    out.with_suffix(".log").write_text(log,encoding="utf8")
    if temp.stat().st_size!=int(fmt.split(".")[1])*1024:
        raise ValueError("Niepełny rozmiar IMG. Zachowano plik częściowy.")
    temp.rename(out)
    return f"{out}\nZweryfikuj wynik dekodowania sektorów w pliku .log. Zachowaj oryginalny SCP.\n{log[-1200:]}"


def selftest():
    with tempfile.TemporaryDirectory() as name:
        folder=Path(name)
        image=folder/"pattern.img"
        image.write_bytes(bytes(range(256))*2880)
        scp=folder/"pattern.scp"
        stop=threading.Event()
        launch(["convert","--format","ibm.720",str(image),str(scp)],stop,60)
        check_scp(scp,160)
        convert(scp,folder,"ibm.720",stop)
        if next(folder.glob("decoded-*.img")).read_bytes()!=image.read_bytes():
            raise ValueError("Niezgodność danych po konwersji IMG → SCP → IMG")


class Flux:
    def __init__(self,host,page):
        self.host=host
        self.found={}
        bar=ttk.Frame(page)
        bar.pack(fill="x",pady=3)
        def combo(values,w):
            c=ttk.Combobox(bar,state="readonly",values=values,width=w)
            if values:
                c.current(0)
            c.pack(side="left",padx=2)
            return c
        def button(text,fn):
            ttk.Button(bar,text=text,command=fn).pack(side="left",padx=2)
        button("Greaseweazle",self.find)
        self.port=combo([],9)
        button("Info GW",lambda:self.start(True))
        ttk.Label(bar,text="Napęd").pack(side="left")
        self.drive=combo(DRIVES,3)
        self.profile=combo(list(PROFILES),28)
        ttk.Label(bar,text="Obroty").pack(side="left")
        self.revs=combo(["3","1","2","5"],3)
        button("Czytaj SCP",self.start)
        bar=ttk.Frame(page)
        bar.pack(fill="x",pady=3)
        button("Sprawdź SCP",self.inspect)
        self.format=combo(FORMATS,11)
        button("SCP → IMG",lambda:self.inspect(True))
        ttk.Label(bar,text="A/B • PC     0–3 • Shugart     Zacznij od testu C0 H0.").pack(side="left",padx=6)

    def find(self):
        def done(found):
            self.found=found
            self.port.set("")
            self.port["values"]=list(found)
            if len(found)==1:
                self.port.current(0)
            self.host.show("\n".join(f"{p} • {v[-1]} • S/N {v[2] or '—'}" for p,v in found.items())
                           or "Nie wykryto Greaseweazle. Sprawdź sterownik USB i tryb kontrolera.")
        self.host.run(ports,"Wyszukiwanie Greaseweazle…",done)

    def start(self,probe=False):
        if self.host.busy:
            return
        port=self.port.get()
        if self.host.app.port:
            return self.host.show("Zakończ nagranie COM przed otwarciem kontrolera.")
        if port not in self.found:
            return self.find()
        args=(self.host.folder,port,self.found[port],self.drive.get(),self.profile.get(),int(self.revs.get()))
        if not probe and not messagebox.askyesno("Greaseweazle",f"{port} • napęd {args[3]} • {args[4]} • {args[5]} obr.\nSprawdź zgodność napędu i zakresu cylindrów. Rozpocząć odczyt?",default="no"):
            return
        stop=threading.Event()
        self.host.run(lambda:capture(*args,stop,probe),"Greaseweazle • trwa komunikacja…",signal=stop)

    def inspect(self,decode=False):
        if self.host.busy:
            return
        name=filedialog.askopenfilename(filetypes=[("SuperCard Pro","*.scp")])
        if name:
            path=Path(name)
            fmt=self.format.get()
            stop=threading.Event()
            self.host.run(lambda:convert(path,self.host.folder,fmt,stop) if decode else check_scp(path),
                          "Analiza SCP…",signal=stop)
