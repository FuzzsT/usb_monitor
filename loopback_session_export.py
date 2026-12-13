"""Portable spreadsheet-friendly CSV bundle for observation metadata."""
import csv
import io
import json
import os
from pathlib import Path
import tempfile
import zipfile

SAMPLE_COLUMNS = ("index", "observed_at", "elapsed_ms", "status", "rows", "tcp", "udp",
                  "loopback", "wildcard", "previous_observed_at", "gap_errors",
                  "appeared", "disappeared", "changed", "error")
MARKER_COLUMNS = ("index", "label", "observed_at", "elapsed_ms", "previous_sample_index")
ENDPOINT_COLUMNS = ("protocol", "family", "local", "remote", "state", "process", "pid", "scope")
EVENT_COLUMNS = ("sample_index", "observed_at", "kind") + tuple(
    side + "_" + key for side in ("before", "after") for key in ENDPOINT_COLUMNS)


def safe_cell(value):
    """Neutralize spreadsheet formula interpretation of textual metadata."""
    if isinstance(value, str):
        if value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(("\t", "\r", "\n")):
            return "'" + value
    return value


def csv_bytes(columns, rows):
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=columns, delimiter=";", extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow({key: safe_cell(row.get(key)) for key in columns})
    return out.getvalue().encode("utf-8-sig")


def event_rows(events):
    for event in events:
        row = {k: event.get(k) for k in ("sample_index", "observed_at", "kind")}
        for side in ("before", "after"):
            endpoint = event.get(side) or {}
            for key in ENDPOINT_COLUMNS:
                row[side + "_" + key] = endpoint.get(key)
        yield row


def export_csv_zip(path, report):
    path = Path(path)
    fd, name = tempfile.mkstemp(prefix=".localhost-", suffix=".zip", dir=path.parent)
    os.close(fd)
    try:
        with zipfile.ZipFile(name, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("timeline.csv", csv_bytes(SAMPLE_COLUMNS, report["samples"]))
            archive.writestr("changes.csv", csv_bytes(EVENT_COLUMNS, event_rows(report["events"])))
            archive.writestr("markers.csv", csv_bytes(MARKER_COLUMNS, report.get("markers", [])))
            summary = {key: value for key, value in report.items() if key not in ("samples", "events", "markers")}
            archive.writestr("summary.json", json.dumps(summary, ensure_ascii=False, indent=2).encode("utf8"))
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)
