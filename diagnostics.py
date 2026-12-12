import ctypes
import os
from pathlib import Path
import subprocess
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import win32service as svc
import win32serviceutil


def service(name):
    try:
        state = win32serviceutil.QueryServiceStatus(name)[1]
        return {svc.SERVICE_RUNNING:"działa",svc.SERVICE_STOPPED:"zatrzymana",
                svc.SERVICE_START_PENDING:"uruchamianie"}.get(state,str(state))
    except Exception as exc:
        return f"brak danych ({getattr(exc,'winerror','?')})"


def hello():
    try:
        api=ctypes.WinDLL("webauthn.dll")
        available=ctypes.c_int()
        query=api.WebAuthNIsUserVerifyingPlatformAuthenticatorAvailable
        query.argtypes=[ctypes.POINTER(ctypes.c_int)]
        query.restype=ctypes.c_long
        result=query(ctypes.byref(available))
        if result:
            return f"błąd 0x{result & 0xffffffff:08X}"
        return "dostępny" if available.value else "niedostępny w aktualnej sesji"
    except (OSError,AttributeError) as error:
        return str(error)


def description(d):
    return f"{d.get('name') or d['id']}  |  {d.get('category')}  |  {d.get('status')}  |  {d.get('service') or '—'}  |  {d.get('connection','')}"


def fingerprint_count():
    try:
        api=ctypes.WinDLL("winbio.dll")
        items, count = ctypes.c_void_p(), ctypes.c_size_t()
        query=api.WinBioEnumBiometricUnits
        query.argtypes=[ctypes.c_uint32,ctypes.POINTER(ctypes.c_void_p),ctypes.POINTER(ctypes.c_size_t)]
        query.restype=ctypes.c_long
        result=query(8,ctypes.byref(items),ctypes.byref(count))
        if result:
            return f"błąd 0x{result & 0xffffffff:08X}"
        if items:
            api.WinBioFree(items)
        return str(count.value)
    except (OSError,AttributeError) as error:
        return str(error)


def report(nodes,selected):
    lines=["DIAGNOSTYKA WINDOWS", "Platformowy uwierzytelniacz WebAuthn • "+hello(),
           "Usługa biometrii WbioSrvc • "+service("WbioSrvc"),
           "Czytniki linii papilarnych widoczne w Windows Biometric Framework • "+fingerprint_count(),
           "Usługa Plug and Play • "+service("PlugPlay"),
           "Dostępność platformy nie potwierdza działania zewnętrznego klucza ani czytnika.",
           "", "INTERFEJSY FIDO HID • U2F / FIDO2"]
    keys=[d for d in nodes.values() if d.get("fido_hid")]
    lines.extend([description(d) for d in keys] or ["Brak rozpoznanej kolekcji HID FIDO w PnP."])
    lines.extend(["Klasa HID nie potwierdza obsługi konkretnego protokołu. Test nie loguje użytkownika.",
                  "", "BIOMETRIA I KAMERY"])
    sensors=[d for d in nodes.values() if d.get("category") in ("Camera","Biometric","Image")]
    lines.extend([description(d) for d in sensors] or ["Brak wykrytych sensorów."])
    lines.extend(["", "ANYWHEREUSB • węzły wykryte po nazwie lub sterowniku nadrzędnym"])
    remote=[description(d) for d in nodes.values() if d.get("via_digi")]
    lines.extend(remote or ["Brak rozpoznanych lokalnych węzłów Digi. Sprawdź stan grupy w Managerze."])
    if selected:
        lines.extend(["","WYBRANY INTERFEJS → URZĄDZENIA NADRZĘDNE"])
        by_id={key.upper():d for key,d in nodes.items()}
        current=selected
        seen=set()
        while current and current["id"] not in seen:
            seen.add(current["id"])
            lines.append(description(current))
            current=by_id.get(str(current.get("parent","")).upper())
    lines.extend(["","PORÓWNANIE", "1. Podłącz sprzęt lokalnie i odśwież raport.",
                  "2. Następnie sprawdź połączenie przez Digi. W Managerze potwierdź Client ID, przydział grupy i Device Status.",
                  "3. Jeśli grupa jest zajęta lub niedostępna, sprawdź System Messages.",
                  "4. Jeśli urządzenie ma status CM, sprawdź jego sterownik w Menedżerze urządzeń.",
                  "Wpis SWD jest profilem opisowym. Nie realizuje funkcji sprzętowych ani uwierzytelniania."])
    return "\n".join(lines)


def digi_list(exe):
    exe=Path(exe)
    if exe.name.lower()!="awusbmanager.exe" or not exe.is_file():
        raise ValueError("Wybierz zainstalowany program awusbmanager.exe firmy Digi.")
    opts=dict(capture_output=True,creationflags=subprocess.CREATE_NO_WINDOW,timeout=25)
    script = r"""
$s=Get-AuthenticodeSignature -LiteralPath $env:USBMON_DIGI_EXE
if ($s.Status -ne 'Valid' -or $s.SignerCertificate.Subject -notmatch 'Digi International') {exit 1}
"""
    result=subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-Command",script],
                          env=dict(os.environ,USBMON_DIGI_EXE=str(exe)),**opts)
    if result.returncode:
        raise ValueError("Nie potwierdzono podpisu Digi. Otwórz Device Status i System Messages w zainstalowanym Managerze.")
    p=subprocess.run([str(exe),"LIST","FULL"],**opts)
    data=(p.stdout+p.stderr).decode("utf8","replace").strip()
    if p.returncode or not data:
        raise RuntimeError(f"Manager nie zwrócił raportu LIST FULL (kod {p.returncode}). "+data[:400])
    return data


def show(app):
    top=tk.Toplevel(app.root)
    top.title("Diagnostyka • FIDO / Windows Hello / AnywhereUSB")
    top.geometry("960x600")
    bar=ttk.Frame(top,padding=6)
    bar.pack(fill="x")
    view=tk.Text(top,wrap="word",font=("Consolas",10),bg="#10243a",fg="#dbebfa")
    scroll=ttk.Scrollbar(top,command=view.yview)
    scroll.pack(side="right",fill="y")
    view.config(yscrollcommand=scroll.set)
    view.pack(fill="both",expand=True)
    def draw(msg):
        if not top.winfo_exists():
            return
        view.config(state="normal")
        view.delete("1.0","end")
        view.insert("end",msg)
        view.config(state="disabled")
    def refresh():
        nodes,selected=app.devices or {},app.selected()
        draw("Sprawdzam dostępność interfejsów Windows…")
        app.worker(lambda:report(nodes,selected),draw,draw)
    def digi():
        exe=filedialog.askopenfilename(parent=top,title="Wskaż Digi AnywhereUSB Manager",
            initialdir=os.environ["ProgramFiles"],filetypes=[("Digi AnywhereUSB Manager","awusbmanager.exe")])
        if exe:
            draw("Pobieranie LIST FULL z Digi AnywhereUSB Manager…")
            app.worker(lambda:digi_list(exe),draw,draw)
    def export():
        if not messagebox.askyesno("Raport","Raport może zawierać nazwy komputerów, adresy i identyfikatory urządzeń. Zapisać lokalnie?",parent=top):
            return
        dest=filedialog.asksaveasfilename(parent=top,defaultextension=".txt",initialfile="USB-diagnostyka.txt")
        if dest:
            Path(dest).write_text(view.get("1.0","end"),encoding="utf-8-sig")
    for title,fn in [("Odśwież PnP / Hello",refresh),("Digi • LIST FULL",digi),
                     ("Opcje logowania",lambda:os.startfile("ms-settings:signinoptions")),("Zapisz TXT",export)]:
        ttk.Button(bar,text=title,command=fn).pack(side="left",padx=2)
    refresh()
