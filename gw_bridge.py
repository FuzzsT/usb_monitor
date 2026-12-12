"""Restricted Greaseweazle host entry point for USB Monitor."""
import sys
from greaseweazle import __version__, cli
from greaseweazle.tools import util, info


def main():
    if len(sys.argv)==3 and sys.argv[1]=="probe":
        usb=util.usb_open(sys.argv[2], mode_check=False)
        model=info.model_id.get(usb.hw_model,{}).get(usb.hw_submodel,"unknown")
        print(f"Host {__version__} | {model} | firmware {usb.version[0]}.{usb.version[1]} | {usb.port_info.device}")
        if usb.update_mode:
            print("Bootloader mode")
            return 1
        return 0
    if len(sys.argv)>1 and sys.argv[1] in ("read","convert"):
        return cli.main()
    return 2


if __name__=="__main__":
    sys.exit(main())
