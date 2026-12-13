"""Portable, bounded test scenarios for the built-in LAB protocol only."""
from dataclasses import dataclass, replace
import json
from pathlib import Path
import re
import time

from lab_simulator import COMMANDS

MAX_FILE_BYTES = 65536
MAX_STEPS = 64
MAX_RUN_STEPS = 128

EXPECTED = {
    "PING": ("LAB:PONG",),
    "STATUS": ("LAB:STATUS IDLE", "LAB:STATUS ACTIVE"),
    "START": ("LAB:ACTIVE",),
    "NEXT": ("LAB:ERROR NOT_ACTIVE", "LAB:VALUE 1", "LAB:VALUE 2"),
    "STOP": ("LAB:IDLE",),
    "RESET": ("LAB:RESET OK",),
}


def validate_expected(command, expected):
    return (isinstance(expected, str) and
            (expected in EXPECTED.get(command, ()) or
             (command == "NEXT" and re.fullmatch(r"LAB:VALUE [1-9][0-9]{0,8}", expected) is not None)))


@dataclass(frozen=True)
class Step:
    command: str
    expected: str


@dataclass(frozen=True)
class Scenario:
    name: str
    protocol: str
    family: str
    delay_ms: int
    repeats: int
    steps: tuple

    def validate(self):
        if not isinstance(self.name, str) or not 1 <= len(self.name.strip()) <= 80 or any(ord(c) < 32 for c in self.name):
            raise ValueError("Nazwa scenariusza: 1–80 znaków bez znaków sterujących.")
        if self.protocol not in ("TCP", "UDP") or self.family not in ("IPv4", "IPv6"):
            raise ValueError("Niepoprawny protokół lub rodzina IP.")
        if type(self.delay_ms) is not int or not 0 <= self.delay_ms <= 2000:
            raise ValueError("Opóźnienie musi wynosić 0–2000 ms.")
        if type(self.repeats) is not int or not 1 <= self.repeats <= 5:
            raise ValueError("Liczba powtórzeń: 1–5.")
        if not isinstance(self.steps, tuple) or not 1 <= len(self.steps) <= MAX_STEPS or self.repeats * len(self.steps) > MAX_RUN_STEPS:
            raise ValueError("Maksymalnie 64 kroki i 128 operacji na przebieg.")
        for step in self.steps:
            if not isinstance(step, Step) or step.command not in COMMANDS or not validate_expected(step.command, step.expected):
                raise ValueError("Niedozwolona komenda LAB lub niepoprawna oczekiwana odpowiedź.")
        return self

    def to_dict(self):
        self.validate()
        return dict(schema=1, name=self.name, protocol=self.protocol, family=self.family,
                    delay_ms=self.delay_ms, repeats=self.repeats,
                    steps=[dict(command=s.command, expected=s.expected) for s in self.steps])

    @classmethod
    def from_dict(cls, data):
        if not isinstance(data, dict) or set(data) != {"schema", "name", "protocol", "family", "delay_ms", "repeats", "steps"}:
            raise ValueError("Niepoprawne pola scenariusza.")
        if type(data["schema"]) is not int or data["schema"] != 1:
            raise ValueError("Nieobsługiwana wersja scenariusza.")
        if not isinstance(data["steps"], list) or not 1 <= len(data["steps"]) <= MAX_STEPS:
            raise ValueError("Niepoprawna liczba kroków.")
        steps = []
        for item in data["steps"]:
            if not isinstance(item, dict) or set(item) != {"command", "expected"}:
                raise ValueError("Niepoprawny krok scenariusza.")
            if not isinstance(item["command"], str):
                raise ValueError("Komenda musi być tekstem.")
            steps.append(Step(item["command"], item["expected"]))
        return cls(data["name"], data["protocol"], data["family"], data["delay_ms"],
                   data["repeats"], tuple(steps)).validate()

    @classmethod
    def load(cls, path):
        with Path(path).open("rb") as stream:
            content = stream.read(MAX_FILE_BYTES + 1)
        if len(content) > MAX_FILE_BYTES:
            raise ValueError("Plik scenariusza przekracza 64 KiB.")
        return cls.from_dict(json.loads(content.decode("utf-8-sig")))

    def save(self, path):
        Path(path).write_text(json.dumps(self.to_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf8")


def demo():
    return Scenario("Demo — cykl urządzenia", "TCP", "IPv4", 100, 1, (
        Step("RESET", "LAB:RESET OK"), Step("STATUS", "LAB:STATUS IDLE"),
        Step("NEXT", "LAB:ERROR NOT_ACTIVE"), Step("START", "LAB:ACTIVE"),
        Step("NEXT", "LAB:VALUE 1"), Step("NEXT", "LAB:VALUE 2"),
        Step("STOP", "LAB:IDLE"), Step("STATUS", "LAB:STATUS IDLE")))


def run(server, scenario, cancel):
    """Run against this already-started LAB instance, never an arbitrary address."""
    scenario.validate()
    if (server.protocol, server.family, server.delay_ms) != (scenario.protocol, scenario.family, scenario.delay_ms):
        raise ValueError("Konfiguracja scenariusza nie odpowiada uruchomionemu LAB.")
    rows = []
    completed = 0
    transport_error = False
    start = time.perf_counter()
    for repetition in range(1, scenario.repeats + 1):
        for step_index, step in enumerate(scenario.steps, start=1):
            if cancel.is_set() or not server.running:
                break
            tick = time.perf_counter()
            try:
                actual = server.request(step.command)
                passed = actual == step.expected
                detail = ""
                completed += 1
            except (OSError, RuntimeError, ValueError) as exc:
                actual = ""
                passed = False
                detail = str(exc)
                transport_error = True
            rows.append(dict(repetition=repetition, step=step_index, command=step.command,
                             expected=step.expected, actual=actual, status="PASS" if passed else "FAIL",
                             elapsed_ms=round((time.perf_counter()-tick)*1000, 2), detail=detail))
            if transport_error:
                break
        if cancel.is_set() or not server.running or transport_error:
            break
    planned = scenario.repeats * len(scenario.steps)
    passed = sum(r["status"] == "PASS" for r in rows)
    return dict(name=scenario.name, scenario=scenario.to_dict(), planned=planned, completed=completed,
                passed=passed, failed=len(rows)-passed, cancelled=cancel.is_set(),
                transport_error=transport_error, elapsed_ms=round((time.perf_counter()-start)*1000, 2),
                rows=rows, success=(passed == planned and not cancel.is_set() and not transport_error))


class ScenarioDraft:
    """Editable copy of a validated scenario; original is unchanged until apply."""
    def __init__(self, profile):
        self.profile = profile.validate()
        self.steps = list(profile.steps)

    def _index(self, index):
        if type(index) is not int or not 0 <= index < len(self.steps):
            raise ValueError("Wybierz krok.")
        return index

    @staticmethod
    def _step(command, expected):
        if command not in COMMANDS or not validate_expected(command, expected):
            raise ValueError("Niepoprawna komenda LAB lub oczekiwana odpowiedź.")
        return Step(command, expected)

    def add(self, command, expected, after=None):
        if len(self.steps) >= MAX_STEPS:
            raise ValueError("Osiągnięto limit 64 kroków.")
        step = self._step(command, expected)
        position = len(self.steps) if after is None else self._index(after) + 1
        self.steps.insert(position, step)
        return position

    def update(self, index, command, expected):
        index = self._index(index)
        self.steps[index] = self._step(command, expected)
        return index

    def duplicate(self, index):
        index = self._index(index)
        step = self.steps[index]
        return self.add(step.command, step.expected, index)

    def remove(self, index):
        index = self._index(index)
        del self.steps[index]
        return min(index, len(self.steps)-1) if self.steps else None

    def move(self, index, offset):
        index = self._index(index)
        if type(offset) is not int or offset not in (-1, 1):
            raise ValueError("Niepoprawny kierunek.")
        target = index + offset
        if 0 <= target < len(self.steps):
            self.steps[index], self.steps[target] = self.steps[target], self.steps[index]
            return target
        return index

    def apply(self, name, repeats):
        if not isinstance(name, str):
            raise ValueError("Nazwa scenariusza musi być tekstem.")
        return replace(self.profile, name=name.strip(), repeats=repeats,
                       steps=tuple(self.steps)).validate()


def presets():
    """Predefined, independent and deterministic LAB-only scenarios."""
    base = demo()
    return (
        base,
        replace(base, name="Kontrola stanu i łączności", steps=(
            Step("RESET", "LAB:RESET OK"), Step("PING", "LAB:PONG"),
            Step("STATUS", "LAB:STATUS IDLE"), Step("START", "LAB:ACTIVE"),
            Step("STATUS", "LAB:STATUS ACTIVE"), Step("STOP", "LAB:IDLE"),
            Step("STATUS", "LAB:STATUS IDLE"))),
        replace(base, name="Obsługa błędów i resetu", steps=(
            Step("RESET", "LAB:RESET OK"), Step("NEXT", "LAB:ERROR NOT_ACTIVE"),
            Step("START", "LAB:ACTIVE"), Step("NEXT", "LAB:VALUE 1"),
            Step("RESET", "LAB:RESET OK"), Step("NEXT", "LAB:ERROR NOT_ACTIVE"),
            Step("START", "LAB:ACTIVE"), Step("NEXT", "LAB:VALUE 1"),
            Step("STOP", "LAB:IDLE"))),
        replace(base, name="Licznik i powtarzalność", steps=(
            Step("RESET", "LAB:RESET OK"), Step("START", "LAB:ACTIVE"),
            *(Step("NEXT", "LAB:VALUE " + str(i)) for i in range(1, 11)),
            Step("STOP", "LAB:IDLE"))),
    )
