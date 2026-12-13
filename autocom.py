"""Receive-only sampling. Scores are heuristic and never indicate authentication."""
import codecs
import re
import time
import serial
from engine import parse_uart

RATES = (115200,9600,19200,38400,57600,4800,2400,1200,230400,460800,921600)
MODES = ("8N1","7E1","8E1","8O1","8N2","7O1")


def classify(raw):
    if len(raw)<8 or len(set(raw))<3:
        return 0,"?"
    if raw.startswith((b"\xff\xfe",b"\xfe\xff")):
        options = ["utf-16"]
    elif raw[1::2].count(0)>len(raw)*.30:
        options = ["utf-16-le"]
    elif raw[::2].count(0)>len(raw)*.30:
        options = ["utf-16-be"]
    elif raw.isascii():
        options = ["ascii"]
    else:
        options = ["utf-8","cp1250"]
    for encoding in options:
        try:
            value = codecs.getincrementaldecoder(encoding)().decode(raw,final=False)
        except UnicodeDecodeError:
            continue
        if not value:
            continue
        chars = sum(c.isprintable() or c in "\r\n\t" for c in value)/len(value)
        common = sum(32<=ord(c)<127 or c in "\r\n\t" for c in value)/len(value)
        if chars<.90 or (encoding=="cp1250" and common<.65):
            continue
        score=55*chars+18*common+min(12,len(value)/4)+10*("\n" in value or "\r" in value)
        score+=5*bool(re.search("[A-Za-z0-9]{3}",value))
        return round(score-(12 if encoding=="cp1250" else 0)),encoding
    return 0,"binary"


def sample(port, mode, stop, seconds=1.5):
    settings=parse_uart(mode)
    port.apply_settings(settings)
    data=bytearray()
    end=time.monotonic()+seconds
    while not stop.is_set() and time.monotonic()<end and len(data)<2048:
        data.extend(port.read(min(2048-len(data),max(1,port.in_waiting))))
    return bytes(data)


def probe(name, stop, progress):
    if not re.fullmatch("COM[0-9]+",name):
        raise ValueError("Wybierz port COM")
    port=serial.Serial(port=None,timeout=.05)
    port.port=name
    port.dtr=False
    port.rts=False
    results=[]
    errors=[]
    def attempt(mode):
        progress(mode)
        try:
            raw=sample(port,mode,stop)
        except (ValueError,serial.SerialException) as exc:
            errors.append(f"{mode}: {exc}")
            progress(errors[-1])
            return
        score,encoding=classify(raw)
        results.append((score,mode,encoding,len(raw)))
    try:
        port.open()
        for rate in RATES:
            if stop.is_set():
                break
            attempt(f"{rate} 8N1")
        ranked=sorted(results,key=lambda x:(-x[0],-x[3]))
        for _,mode,_,size in ranked[:2]:
            if size:
                for framing in MODES[1:]:
                    if not stop.is_set():
                        attempt(mode.split()[0]+" "+framing)
    finally:
        port.close()
    if stop.is_set():
        raise RuntimeError("Anulowano Auto COM")
    if not results:
        raise RuntimeError("Błędy odczytu COM: " + "; ".join(errors))
    return sorted(results,key=lambda x:-x[0])


def preview(raw,encoding):
    if encoding in ("utf-8","ascii","utf-16-le","utf-16-be","utf-16","cp1250"):
        return "  " + repr(raw[:96].decode(encoding,errors="replace"))
    return ""
