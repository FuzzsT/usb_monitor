"""Bounded metadata-only localhost observation session. No packet capture."""
from collections import deque
from copy import deepcopy
from datetime import datetime, timezone
import time

from loopback_diag import diff_snapshots


class ObservationSession:
    INTERVALS = (1, 3, 5, 10)

    def __init__(self, sample_limit=300, event_limit=10000, marker_limit=300):
        if sample_limit < 1 or event_limit < 1 or marker_limit < 1:
            raise ValueError("Limits must be positive")
        self.sample_limit = sample_limit
        self.event_limit = event_limit
        self.marker_limit = marker_limit
        self.clear()

    def clear(self):
        if getattr(self, "running", False):
            raise ValueError("Stop observation first")
        self.running = False
        self.started_at = self.ended_at = self.started_clock = None
        self.duration_ms = None
        self.interval_s = 3
        self.stop_reason = None
        self.samples = []
        self.markers = []
        self.events = deque(maxlen=self.event_limit)
        self.previous = None
        self.errors_since_success = 0
        self.errors = self.dropped = 0
        self.counts = dict(appeared=0, disappeared=0, changed=0)

    def start(self, interval_s=3):
        if self.started_at is not None:
            raise ValueError("Clear the previous session first")
        if interval_s not in self.INTERVALS:
            raise ValueError("Unsupported interval")
        self.interval_s = interval_s
        self.started_at = datetime.now(timezone.utc).isoformat()
        self.started_clock = time.monotonic()
        self.running = True

    def elapsed(self):
        if self.started_clock is None:
            return 0
        return self.duration_ms if self.duration_ms is not None else round(
            (time.monotonic() - self.started_clock) * 1000)

    def stop(self, reason="manual"):
        if self.running:
            self.duration_ms = self.elapsed()
            self.ended_at = datetime.now(timezone.utc).isoformat()
            self.running = False
            self.stop_reason = reason
            self.previous = None

    def record(self, snapshot=None, error=None):
        if not self.running:
            return None
        if (snapshot is None) == (error is None):
            raise ValueError("Expected exactly one snapshot or error")
        item = dict(index=len(self.samples) + 1, elapsed_ms=self.elapsed(),
                    observed_at=datetime.now(timezone.utc).isoformat(),
                    status="error" if error is not None else "ok",
                    rows=None, tcp=None, udp=None, loopback=None, wildcard=None,
                    previous_observed_at=None, gap_errors=self.errors_since_success,
                    appeared=0, disappeared=0, changed=0, error=None)
        if error is not None:
            self.errors += 1
            self.errors_since_success += 1
            item["error"] = str(error)[:1024]
        else:
            current = deepcopy(snapshot)
            rows = current["rows"]
            item.update(observed_at=current["observed_at"], rows=len(rows),
                        tcp=sum(r["protocol"] == "TCP" for r in rows),
                        udp=sum(r["protocol"] == "UDP" for r in rows),
                        loopback=sum(r["scope"] == "loopback" for r in rows),
                        wildcard=sum(r["scope"] == "wildcard" for r in rows),
                        previous_observed_at=self.previous["observed_at"] if self.previous else None)
            changes = diff_snapshots(self.previous, current)
            for event in changes:
                item[event["kind"]] += 1
                self.counts[event["kind"]] += 1
                if len(self.events) == self.event_limit:
                    self.dropped += 1
                self.events.append(dict(event, sample_index=item["index"]))
            self.previous = current
            self.errors_since_success = 0
        self.samples.append(item)
        if len(self.samples) >= self.sample_limit:
            self.stop("sample_limit")
        return deepcopy(item)

    def add_marker(self, label):
        if not self.running:
            raise ValueError("Sesja nie jest uruchomiona")
        if len(self.markers) >= self.marker_limit:
            raise ValueError(f"Limit znaczników: {self.marker_limit}")
        if not isinstance(label, str):
            raise ValueError("Znacznik musi być tekstem")
        label = label.strip()
        if not label or len(label) > 120 or any(ord(c) < 32 or 0xD800 <= ord(c) <= 0xDFFF for c in label):
            raise ValueError("Wpisz od 1 do 120 znaków bez znaków sterujących")
        item = dict(index=len(self.markers)+1, label=label, elapsed_ms=self.elapsed(),
                    observed_at=datetime.now(timezone.utc).isoformat(),
                    previous_sample_index=len(self.samples) or None)
        self.markers.append(item)
        return deepcopy(item)

    def events_for(self, index):
        return [e for e in self.events if e["sample_index"] == index]

    def report(self):
        if self.started_at is None:
            return None
        return deepcopy(dict(schema=1, started_at=self.started_at, ended_at=self.ended_at,
                             running=self.running, stop_reason=self.stop_reason,
                             elapsed_ms=self.elapsed(), interval_s=self.interval_s,
                             sample_limit=self.sample_limit, event_limit=self.event_limit, marker_limit=self.marker_limit,
                             samples=self.samples, markers=self.markers, counts=self.counts, errors=self.errors,
                             events=list(self.events), dropped_events=self.dropped,
                             note="Observed endpoint metadata only. Times are observation times; "
                                  "brief or inaccessible sockets may be missed. A failed sample creates "
                                  "a gap until the next successful observation. Oldest details may be dropped. "
                                  "Markers are manual notes, not verified device events."))


def series_segments(samples, key):
    """Consecutive successful values; do not draw lines over errors or unknown baseline deltas."""
    if key not in ("tcp", "udp", "rows", "appeared", "disappeared", "changed"):
        raise ValueError("Unsupported metric")
    segments = []
    current = []
    for sample in samples:
        value = sample.get(key)
        unknown_delta = key in ("appeared", "disappeared", "changed") and (
            sample["previous_observed_at"] is None or sample["gap_errors"] > 0)
        if sample["status"] != "ok" or value is None or unknown_delta:
            if current:
                segments.append(current)
                current = []
            continue
        current.append((sample["elapsed_ms"], value))
    if current:
        segments.append(current)
    return segments
