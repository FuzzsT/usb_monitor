"""Reject mismatched Windows executable architecture in CI."""
import argparse
import struct
from pathlib import Path

MACHINES = {"x86": 0x014c, "x64": 0x8664}


def machine(path):
    with open(path, "rb") as f:
        header = f.read(64)
        if len(header) != 64 or header[:2] != b"MZ":
            raise ValueError(f"{path}: missing DOS header")
        f.seek(struct.unpack_from("<I", header, 60)[0])
        pe = f.read(6)
    if len(pe) != 6 or pe[:4] != b"PE\0\0":
        raise ValueError(f"{path}: missing PE header")
    return struct.unpack_from("<H", pe, 4)[0]


def verify(arch, paths):
    for path in paths:
        actual = machine(path)
        if actual != MACHINES[arch]:
            raise RuntimeError(f"{path}: machine 0x{actual:04x}, expected {arch}")
        print(f"PASS {arch}: {path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("arch", choices=tuple(MACHINES))
    parser.add_argument("files", nargs="+", type=Path)
    args = parser.parse_args()
    verify(args.arch, args.files)
