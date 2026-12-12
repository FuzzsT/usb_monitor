import win32api as api
import win32con as con
import pywintypes


def displays():
    found = {}
    for i in range(64):
        try:
            a = api.EnumDisplayDevices(None, i, 0)
        except pywintypes.error:
            break
        if not (a.StateFlags & 1):
            continue
        paths = []
        for j in range(16):
            try:
                monitor = api.EnumDisplayDevices(a.DeviceName, j, 1)
            except pywintypes.error:
                break
            if monitor.StateFlags & 1 and monitor.DeviceID:
                paths.append(monitor.DeviceID.upper())
        if len(paths) != 1 or paths[0] in found:
            raise ValueError("Nie można rozróżnić ekranów. Użyj trybu Rozszerz i sprawdź połączenia.")
        mode = api.EnumDisplaySettings(a.DeviceName, con.ENUM_CURRENT_SETTINGS)
        found[paths[0]] = dict(name=a.DeviceName, x=mode.Position_x, y=mode.Position_y,
                                w=mode.PelsWidth, h=mode.PelsHeight, primary=bool(a.StateFlags & 4))
    if not found or sum(d["primary"] for d in found.values()) != 1:
        raise ValueError("Brak jednoznacznego ekranu głównego")
    return found


def plan(current, saved):
    if current.keys()!=saved.keys() or not saved:
        raise ValueError("Inny zestaw ścieżek ekranów. Nie zmieniono układu.")
    if sum(bool(d["primary"]) for d in saved.values()) != 1:
        raise ValueError("Błędny ekran główny")
    result = []
    for key, old in saved.items():
        now = current[key]
        if (now["w"],now["h"]) != (old["w"],old["h"]):
            raise ValueError("Zmieniono rozdzielczość lub obrót. Sprawdź ustawienia Windows.")
        if old["primary"] and (old["x"] or old["y"]):
            raise ValueError("Błędne położenie ekranu głównego")
        result.append((now["name"], old))
    return sorted(result,key=lambda p:not p[1]["primary"])


def apply(current, saved):
    operations = plan(current, saved)
    for test in (True,False):
        for name, pos in operations:
            mode = api.EnumDisplaySettings(name, con.ENUM_CURRENT_SETTINGS)
            mode.Fields = con.DM_POSITION
            mode.Position_x, mode.Position_y = pos["x"], pos["y"]
            flags = 2 if test else 0x10000001
            if pos["primary"]:
                flags |= 0x10
            rc = api.ChangeDisplaySettingsEx(name,mode,flags)
            if rc != 0:
                raise RuntimeError(f"Windows odrzucił zmianę {name} ({rc})")
    if api.ChangeDisplaySettingsEx(None,None,0) != 0:
        raise RuntimeError("Nie udało się zastosować układu")


def restore(saved):
    before = displays()
    plan(before, saved)
    try:
        apply(before,saved)
        after = displays()
        if any(any(after[k][f]!=v[f] for f in ("x","y","primary")) for k,v in saved.items()):
            raise RuntimeError("Windows nie potwierdził układu")
    except Exception:
        apply(displays(),before)
        raise
