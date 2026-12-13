"""Bounded history and comparison of results from the built-in LAB runner."""
from collections import deque
from copy import deepcopy
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
from statistics import mean


def summary(run):
    observed = [row["elapsed_ms"] for row in run["rows"] if row["actual"]]
    return dict(planned=run["planned"], completed=run["completed"], passed=run["passed"],
                failed=run["failed"], elapsed_ms=run["elapsed_ms"],
                mean_ms=round(mean(observed), 2) if observed else None,
                min_ms=min(observed) if observed else None,
                max_ms=max(observed) if observed else None)


def signature(run):
    profile = run["scenario"]
    return (profile["repeats"], tuple((s["command"], s["expected"]) for s in profile["steps"]))


def compare(first, second):
    a, b = summary(first), summary(second)
    same_steps = signature(first) == signature(second)
    comparable = (same_steps and a["completed"] == a["planned"] and b["completed"] == b["planned"]
                  and a["mean_ms"] is not None and b["mean_ms"] is not None)
    config = ("protocol", "family", "delay_ms")
    settings_changed = any(first["scenario"][key] != second["scenario"][key] for key in config)
    return dict(first=a, second=b, same_steps=same_steps, comparable=comparable,
                settings_changed=settings_changed,
                delta_mean_ms=round(b["mean_ms"]-a["mean_ms"], 2) if comparable else None,
                delta_passed=b["passed"]-a["passed"] if same_steps else None)


def safe_csv(value):
    """Keep user-supplied scenario names/details from becoming spreadsheet formulas."""
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


class RunHistory:
    def __init__(self, limit=25):
        if type(limit) is not int or limit < 1:
            raise ValueError("History limit must be positive")
        self.items = deque(maxlen=limit)
        self.next_id = 1
        self.dropped = 0

    def add(self, result):
        record = deepcopy(result)
        record.update(run_id=self.next_id, recorded_at=datetime.now(timezone.utc).isoformat())
        self.next_id += 1
        if len(self.items) == self.items.maxlen:
            self.dropped += 1
        self.items.append(record)
        return deepcopy(record)

    def snapshot(self):
        return dict(schema=1, dropped=self.dropped, runs=deepcopy(list(self.items)))

    def export_json(self, path):
        Path(path).write_text(json.dumps(self.snapshot(), ensure_ascii=False, indent=2) + "\n", encoding="utf8")

    def export_csv(self, path):
        fields = ("run_id", "recorded_at", "scenario", "protocol", "family", "delay_ms", "planned",
                  "completed", "passed", "failed", "cancelled", "transport_error", "repetition", "step",
                  "command", "expected", "actual", "status", "elapsed_ms", "detail")
        with Path(path).open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            for run in self.items:
                profile = run["scenario"]
                metadata = dict(run_id=run["run_id"], recorded_at=run["recorded_at"], scenario=run["name"],
                                protocol=profile["protocol"], family=profile["family"], delay_ms=profile["delay_ms"],
                                planned=run["planned"], completed=run["completed"], passed=run["passed"],
                                failed=run["failed"], cancelled=run["cancelled"], transport_error=run["transport_error"])
                for step in run["rows"] or [{}]:
                    row = dict(metadata, **step)
                    writer.writerow({key: safe_csv(row.get(key, "")) for key in fields})
