"""Local SQLite persistence for synthetic LAB results, with in-memory fallback."""
from collections import deque
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime
import json
import math
import os
from pathlib import Path
import sqlite3

from lab_history import RunHistory
from lab_scenario import Scenario, MAX_RUN_STEPS

MAX_RECORD = 512 * 1024


def default_path():
    return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "USB_Emulator" / "lab-history.sqlite3"


def _number(value):
    return (type(value) in (int, float) and math.isfinite(value) and value >= 0)


def _validate_result(result):
    if not isinstance(result, dict):
        raise ValueError("Niepoprawny wynik LAB.")
    profile = Scenario.from_dict(result["scenario"])
    planned = profile.repeats * len(profile.steps)
    if result["name"] != profile.name or result["planned"] != planned:
        raise ValueError("Niezgodny profil wyniku LAB.")
    if not isinstance(result["rows"], list) or len(result["rows"]) > min(MAX_RUN_STEPS, planned):
        raise ValueError("Niepoprawne kroki wyniku LAB.")
    for key in ("completed", "passed", "failed"):
        if type(result[key]) is not int or not 0 <= result[key] <= planned:
            raise ValueError("Niepoprawny licznik wyniku LAB.")
    for key in ("cancelled", "transport_error", "success"):
        if type(result[key]) is not bool:
            raise ValueError("Niepoprawny status wyniku LAB.")
    if not _number(result["elapsed_ms"]):
        raise ValueError("Niepoprawny czas wyniku LAB.")
    rows = result["rows"]
    for i, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError("Niepoprawny krok LAB.")
        repetition, index = divmod(i, len(profile.steps))
        step = profile.steps[index]
        if (row["repetition"], row["step"], row["command"], row["expected"]) != (repetition+1, index+1, step.command, step.expected):
            raise ValueError("Krok niezgodny ze scenariuszem.")
        if row["status"] not in ("PASS", "FAIL") or not _number(row["elapsed_ms"]):
            raise ValueError("Niepoprawny status kroku LAB.")
        if not isinstance(row["actual"], str) or not isinstance(row["detail"], str):
            raise ValueError("Niepoprawne dane odpowiedzi LAB.")
        if (row["status"] == "PASS") != (row["actual"] == row["expected"]):
            raise ValueError("Niezgodny wynik kroku LAB.")
    passed = sum(row["status"] == "PASS" for row in rows)
    completed = sum(bool(row["actual"]) for row in rows)
    if (result["passed"], result["failed"], result["completed"]) != (passed, len(rows)-passed, completed):
        raise ValueError("Niezgodne podsumowanie LAB.")
    if result["success"] != (passed == planned and not result["cancelled"] and not result["transport_error"]):
        raise ValueError("Niezgodny status przebiegu LAB.")
    return result


class PersistentHistory(RunHistory):
    """SQLite is authoritative when enabled; failed writes fall back to local memory."""
    def __init__(self, path=None, limit=25):
        super().__init__(limit)
        self.path = Path(path) if path is not None else default_path()
        self.enabled = True
        self.status = "Wczytywanie historii…"
        self.storage_error = None
        self.pending = deque(maxlen=limit)
        self.pending_dropped = 0
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.connection() as db:
                version = db.execute("PRAGMA user_version").fetchone()[0]
                if version not in (0, 1):
                    raise ValueError("Nieobsługiwana wersja bazy LAB.")
                db.execute("CREATE TABLE IF NOT EXISTS runs (id INTEGER PRIMARY KEY AUTOINCREMENT, recorded_at TEXT NOT NULL, result TEXT NOT NULL)")
                db.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value INTEGER NOT NULL)")
                db.execute("INSERT OR IGNORE INTO settings VALUES ('autosave', 1)")
                db.execute("INSERT OR IGNORE INTO settings VALUES ('dropped', 0)")
                db.execute("PRAGMA user_version = 1")
                self.enabled = bool(db.execute("SELECT value FROM settings WHERE key='autosave'").fetchone()[0])
            self._reload()
            self._set_status()
        except (OSError, sqlite3.Error, ValueError, TypeError, KeyError, OverflowError) as exc:
            self._fallback(exc)

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.path, timeout=.25)
        try:
            with db:
                yield db
        finally:
            db.close()

    def _fallback(self, exc):
        self.enabled = False
        self.storage_error = str(exc)
        self._set_status()

    def _set_status(self):
        self.status = ("Zapis automatyczny: włączony • " + self.path.name if self.enabled
                       else f"Zapis automatyczny: wyłączony • niezapisane przebiegi: {len(self.pending)}")
        if self.storage_error:
            self.status += " • Błąd bazy: " + self.storage_error

    def _reload(self):
        with self.connection() as db:
            rows = db.execute("SELECT id, recorded_at, CASE WHEN length(result)<=? THEN result ELSE NULL END "
                              "FROM runs ORDER BY id DESC LIMIT ?", (MAX_RECORD, self.items.maxlen)).fetchall()
            dropped = db.execute("SELECT value FROM settings WHERE key='dropped'").fetchone()[0]
        records = []
        for ident, timestamp, payload in reversed(rows):
            datetime.fromisoformat(timestamp)
            if payload is None:
                raise ValueError("Zbyt duży zapis LAB.")
            result = _validate_result(json.loads(payload))
            result.update(run_id=ident, recorded_at=timestamp)
            records.append(result)
        self.items.clear()
        self.items.extend(records)
        self.next_id = (records[-1]["run_id"] + 1) if records else 1
        self.dropped = dropped

    def _flush(self, enable_setting=False):
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            if enable_setting:
                db.execute("UPDATE settings SET value=1 WHERE key='autosave'")
            for record in self.pending:
                data = {k: v for k, v in record.items() if k not in ("run_id", "recorded_at")}
                payload = json.dumps(_validate_result(data), ensure_ascii=False, allow_nan=False)
                if len(payload.encode("utf8")) > MAX_RECORD:
                    raise ValueError("Zbyt duży zapis LAB.")
                db.execute("INSERT INTO runs(recorded_at, result) VALUES (?, ?)",
                           (record["recorded_at"], payload))
            deleted = db.execute("DELETE FROM runs WHERE id NOT IN "
                                 "(SELECT id FROM runs ORDER BY id DESC LIMIT ?)", (self.items.maxlen,)).rowcount
            db.execute("UPDATE settings SET value=value+? WHERE key='dropped'", (deleted+self.pending_dropped,))
        # Commit succeeded: do not insert these records again even if reload fails.
        self.pending.clear()
        self.pending_dropped = 0
        self._reload()

    def add(self, result):
        record = super().add(result)
        if len(self.pending) == self.pending.maxlen:
            self.pending_dropped += 1
        self.pending.append(record)
        try:
            if self.enabled:
                self._flush()
            self._set_status()
        except (OSError, sqlite3.Error, ValueError, TypeError, KeyError, OverflowError) as exc:
            self._fallback(exc)
        return deepcopy(self.items[-1])

    def set_enabled(self, enabled):
        enabled = bool(enabled)
        try:
            if enabled:
                self._flush(enable_setting=True)
                self.enabled = True
            else:
                self.enabled = False
                with self.connection() as db:
                    db.execute("UPDATE settings SET value=0 WHERE key='autosave'")
            self.storage_error = None
            self._set_status()
        except (OSError, sqlite3.Error, ValueError, TypeError, KeyError, OverflowError) as exc:
            self._fallback(exc)
        return self.enabled
