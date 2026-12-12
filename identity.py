import re


def mac(value):
    clean = re.sub(r"[:-]", "", str(value or "")).upper()
    if not re.fullmatch("[0-9A-F]{12}",clean) or clean in ("0"*12,"F"*12):
        return ""
    return ":".join(clean[i:i+2] for i in range(0,12,2))


def fido(d):
    ids = str(d.get("hardware_ids",""))+";"+str(d.get("compatible_ids",""))
    return (d["id"].upper().startswith("HID\\") or d.get("category")=="HIDClass") and bool(
        re.search(r"UP:F1D0_U:0001\b",ids,re.I))


def describe(devices, adapters):
    nodes = {k.upper():v for k,v in devices.items()}
    mapping = {}
    for a in adapters:
        if a.get("id"):
            mapping.setdefault(a["id"].upper(),[]).append(a)
    for d in devices.values():
        d["mac"] = d["permanent_mac"] = ""
        d.pop("mac_source",None)
        d.pop("interface_guid",None)
        lineage = []
        p = d
        while p and len(lineage)<24 and not any(p is q for q in lineage):
            lineage.append(p)
            p = nodes.get(str(p.get("parent","")).upper())
        ident = d["id"].upper()
        kind = str(d.get("category") or "").lower()
        service = str(d.get("service") or "").lower()
        fields = ("name","service","manufacturer","hardware_ids","inf")
        text = " ".join(str(d.get(k) or "") for k in fields).lower()
        usb = any(n["id"].upper().startswith(("USB\\","USBSTOR\\","USBPRINT\\")) for n in lineage)
        remote = any(re.search(r"anywhere[\s-]*usb|awusb|awusbhub",str(n.get(k) or ""),re.I)
                     for n in lineage for k in fields)
        virtual = ident.startswith(("SWD\\","VMBUS\\","COM0COM\\","ROOT\\VIRTUAL")) or bool(
            re.search(r"\bvirtual\b|wirtualn|vhci|vusb|usbip",text))
        nics = mapping.get(ident,[])
        if len(nics)==1:
            a = nics[0]
            d["mac"] = mac(a.get("mac"))
            d["permanent_mac"] = mac(a.get("permanent"))
            d["interface_guid"] = a["guid"]
            virtual |= bool(a.get("virtual"))
        tags = []
        if service in ("usbhub","usbhub3") or ident.startswith("USB\\ROOT_HUB") or (
                kind=="usb" and ("hub" in text or "koncentrator" in text)):
            tags.append("Hub USB")
        if kind=="cdrom" or service=="cdrom":
            tags.append("USB CD/DVD" if usb else "CD/DVD")
        if kind=="smartcardreader":
            tags.append("Czytnik kart inteligentnych")
        elif kind=="sdhost":
            tags.append("Kontroler SD")
        elif kind in ("diskdrive","usb","usbdevice","scsiadapter","mtd","") and re.search(
                r"card[ _-]*reader|czytnik kart|multi[ _-]*card|sd[/ _-]?mmc|sd[ _-]*reader|rtsuer|rtsper", text):
            tags.append("Czytnik kart pamięci")
        if fido(d):
            tags.append("FIDO HID")
        if remote:
            tags.append("AnywhereUSB")
        if virtual:
            tags.append("Wirtualne / programowe")
        if usb and not any("USB" in t for t in tags):
            tags.append("USB")
        d["connection"] = " • ".join(tags)
        d["via_usb"] = usb
        d["via_digi"] = remote
        d["virtual_hint"] = virtual or remote
        d["fido_hid"] = fido(d)


    # Associate a single NIC with its composite physical USB parent only.
    children = {}
    for d in devices.values():
        if d["mac"] and d["id"].upper().startswith("USB\\") and "&MI_" in d["id"].upper():
            parent = str(d.get("parent","")).upper()
            children.setdefault(parent,[]).append(d)
    for parent, items in children.items():
        p = nodes.get(parent)
        if p and len(items)==1 and not p["mac"] and "Hub USB" not in p["connection"] and parent.startswith("USB\\VID_"):
            p["mac"] = items[0]["mac"]
            p["permanent_mac"] = items[0]["permanent_mac"]
            p["mac_source"] = items[0]["id"]


def retry_delay(attempt):
    return (600,1200,2400,4000,6000,8000)[attempt] if 0<=attempt<6 else None



def has_tag(d, tag):
    if tag=="Z adresem MAC":
        return bool(d.get("mac"))
    if tag=="USB":
        return d.get("via_usb",False)
    if tag=="Wirtualne":
        return d.get("virtual_hint",False)
    return tag in d.get("connection","")
