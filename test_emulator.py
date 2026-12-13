import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from usb_emulator import Profile, source_info, Session


class Tests(unittest.TestCase):
    def test_profile(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'profile.json'
            p = Profile.load(path)
            self.assertTrue(p.serial.startswith('LAB-'))
            self.assertEqual(p, Profile.load(path))
            p.serial = 'LAB-001'
            p.save(path)
            self.assertEqual(p, Profile.load(path))
            p.serial = ''
            with self.assertRaises(ValueError):
                p.save(path)
            self.assertEqual(Profile.load(path).serial, 'LAB-001')

    def test_sources(self):
        self.assertEqual(source_info({'id': r'USB\VID_0001&PID_0002\009', 'serial': ''})[1], '009 (ID)')
        self.assertEqual(source_info({'device': {'serial': '0012'}})[1], '0012')
        self.assertEqual(source_info({'id': r'USB\VID_0001&PID_0002\4&55&0&1'})[1], '—')

    def test_session(self):
        s = Session('LAB-001')
        self.assertEqual(s.request('SN'), 'LAB-001')
        self.assertEqual(s.request('PING'), 'PONG')
        self.assertEqual((s.tx, s.rx), (2, 2))
        with self.assertRaises(ValueError):
            s.request('INVALID')
        self.assertEqual(s.tx, 2)

    def test_application(self):
        from usb_emulator import target_for
        with TemporaryDirectory() as folder:
            video = Path(folder) / "camera.avi"
            self.assertEqual(target_for(video), "obs64.exe")
            side = video.with_suffix(".avi.target.json")
            side.write_text('{"target":"example.exe"}')
            self.assertEqual(target_for(video), "example.exe")
            side.write_text('{"target":"../example.exe"}')
            with self.assertRaises(ValueError):
                target_for(video)
            self.assertEqual(target_for(Path(folder) / "other.jsonl"), "")

    def test_app_cycle(self):
        from usb_emulator import supervise
        from threading import Event
        from unittest.mock import patch
        stop = Event()
        log = []
        def report(msg):
            log.append(msg)
            if log.count("Czekam na example.exe") == 2:
                stop.set()
        with patch("usb_emulator.running", side_effect=[True, True, False, False, True]):
            supervise(Profile(target="example.exe", delay=0), stop, report)
        self.assertEqual(sum(m.startswith("Start") for m in log), 1)
        self.assertEqual(log.count("Czekam na example.exe"), 2)

    def test_interactive_loopback(self):
        import json
        import socket
        import threading
        import engine
        with TemporaryDirectory() as folder:
            path = Path(folder) / "recording.jsonl"
            events = [{"event":"start","device":{"id":"TEST"},"ms":0},
                      {"event":"tx","hex":"50494e47","ms":0},
                      {"event":"rx","hex":"504f4e47","ms":1},
                      {"event":"stop","ms":2}]
            path.write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf8")
            stop = threading.Event()
            peers = []
            def report(msg):
                if msg.startswith("Połącz klienta TCP"):
                    port = int(msg.rsplit(":", 1)[1])
                    sock = socket.create_connection(("127.0.0.1", port), timeout=3)
                    peers.append(sock)
                    self.addCleanup(sock.close)
                    sock.sendall(b"PING")
            engine.replay(path, stop, report, interactive=True)
            self.assertEqual(peers[0].makefile("rb").read(), b"PONG")

    def test_target_rejects_windows_paths(self):
        for name in (r"C:\\test.exe", r"..\\test.exe", "test.exe:stream.exe", "test.exe\n"):
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    Profile(target=name).validate()

    def test_recording_summary(self):
        from usb_emulator import recording_summary
        import json
        with TemporaryDirectory() as folder:
            path = Path(folder) / "sample.jsonl"
            events = [{"event":"start","device":{"id":"LAB"},"ms":0}, {"event":"rx","hex":"0102","ms":10}, {"event":"stop","ms":20}]
            path.write_text("".join(json.dumps(e)+"\n" for e in events), encoding="utf8")
            self.assertIn("RX 2 B", recording_summary(path))

    def test_recording_integrity(self):
        from usb_emulator import file_digest, verify_recording
        with TemporaryDirectory() as folder:
            path = Path(folder) / "recording.avi"
            path.write_bytes(b"abc")
            digest = file_digest(path)
            self.assertEqual(digest, "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")
            verify_recording(path, digest)
            path.write_bytes(b"changed")
            with self.assertRaises(ValueError):
                verify_recording(path, digest)

    def test_loopback_classification(self):
        import socket
        from types import SimpleNamespace as Conn
        import psutil
        import loopback_diag as diag
        def conn(host, remote=(), mode=socket.SOCK_STREAM, status=psutil.CONN_LISTEN, family=socket.AF_INET):
            return Conn(laddr=(host, 38001), raddr=remote, type=mode, status=status, family=family, pid=12)
        self.assertEqual(diag.classify(conn("127.0.0.42"))["scope"], "loopback")
        self.assertEqual(diag.classify(conn("::1", family=socket.AF_INET6))["local"], "[::1]:38001")
        self.assertEqual(diag.classify(conn("::ffff:127.0.0.1", family=socket.AF_INET6))["scope"], "loopback")
        self.assertEqual(diag.classify(conn("0.0.0.0"))["scope"], "wildcard")
        self.assertEqual(diag.classify(conn("::", family=socket.AF_INET6))["scope"], "wildcard")
        self.assertEqual(diag.classify(conn("0.0.0.0", mode=socket.SOCK_DGRAM))["state"], "BOUND")
        self.assertIsNone(diag.classify(conn("192.0.2.1")))
        self.assertIsNone(diag.classify(conn("0.0.0.0", ("192.0.2.2", 80), status="ESTABLISHED")))
        self.assertEqual(diag.classify(conn("127.0.0.1", ("127.0.0.1", 9042), status="ESTABLISHED"))["remote"],
                         "127.0.0.1:9042")

    def test_loopback_snapshot_filter_access(self):
        import socket
        from types import SimpleNamespace as Conn
        from unittest.mock import Mock
        import psutil
        import loopback_diag as diag
        def conn(host, port, kind, pid):
            return Conn(laddr=(host, port), raddr=(), type=kind, status=psutil.CONN_LISTEN,
                        family=socket.AF_INET, pid=pid)
        records = [conn("127.0.0.1", 1010, socket.SOCK_STREAM, 7),
                   conn("127.0.0.1", 1011, socket.SOCK_DGRAM, 7),
                   conn("0.0.0.0", 1012, socket.SOCK_DGRAM, 8),
                   conn("192.0.2.1", 1013, socket.SOCK_STREAM, 9)]
        def lookup(pid):
            if pid == 8:
                raise psutil.AccessDenied(pid)
            return "demo.exe"
        name = Mock(side_effect=lookup)
        report = diag.snapshot(records, name)
        self.assertEqual(name.call_count, 2)
        self.assertEqual(len(report["rows"]), 3)
        self.assertEqual(len(diag.matching_rows(report, "DEMO.EXE")), 2)
        self.assertEqual(len(diag.matching_rows(report, protocol="UDP")), 2)
        self.assertEqual(len(diag.matching_rows(report, protocol="UDP", include_wildcard=False)), 1)
        self.assertEqual(diag.matching_rows(report, "1012")[0]["process"], "")
        self.assertIn("+00:00", report["observed_at"])


    def test_loopback_history_delta_and_limit(self):
        from loopback_diag import History
        first = dict(protocol="TCP", family="IPv4", local="127.0.0.1:12000",
                     remote="127.0.0.1:12001", scope="loopback", pid=9,
                     state="ESTABLISHED", process="demo.exe")
        updated = dict(first, state="CLOSE_WAIT")
        added = dict(first, local="127.0.0.1:12002")
        def report(rows, stamp):
            return dict(rows=rows, observed_at=stamp)
        h = History(limit=2)
        self.assertEqual(h.observe(report([first], "t0")), [])
        self.assertEqual(h.observe(report([first], "t1")), [])
        changes = h.observe(report([updated, added], "t2"))
        self.assertEqual({e["kind"] for e in changes}, {"changed", "appeared"})
        change = next(e for e in changes if e["kind"] == "changed")
        self.assertEqual((change["before"], change["after"]), (first, updated))
        self.assertEqual(change["observed_at"], "t2")
        self.assertEqual(h.observe(report([added], "t3"))[0]["kind"], "disappeared")
        self.assertEqual((len(h.events), h.dropped), (2, 1))
        h.clear()
        self.assertEqual((len(h.events), h.dropped), (0, 0))
        self.assertEqual(h.observe(report([added], "t4")), [])

    def test_loopback_history_duplicate_rows(self):
        from loopback_diag import diff_snapshots
        row = dict(protocol="UDP", family="IPv4", local="127.0.0.1:12345",
                   remote="", scope="loopback", pid=8, state="BOUND", process="demo.exe")
        before = dict(rows=[row, row], observed_at="t0")
        after = dict(rows=[row], observed_at="t1")
        events = diff_snapshots(before, after)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["kind"], "disappeared")
        self.assertEqual(events[0]["before"], row)

    def test_snapshot_comparison(self):
        from loopback_diag import SnapshotComparison
        row = dict(protocol="TCP", family="IPv4", local="127.0.0.1:12345",
                   remote="", scope="loopback", pid=8, state="LISTEN", process="before.exe")
        removed = dict(row, local="127.0.0.1:12346")
        updated = dict(row, state="CLOSE_WAIT", process="after.exe")
        added = dict(row, protocol="UDP", local="0.0.0.0:12347", scope="wildcard",
                     state="BOUND")
        a = dict(rows=[row, removed], observed_at="t0")
        b = dict(rows=[updated, added], observed_at="t1")
        comp = SnapshotComparison()
        self.assertIsNone(comp.report())
        with self.assertRaises(ValueError):
            comp.capture("B", b)
        comp.capture("A", a)
        self.assertFalse(comp.report()["complete"])
        row["state"] = "MUTATED"
        comp.capture("B", b)
        report = comp.report()
        self.assertTrue(report["complete"])
        self.assertEqual(report["counts"], dict(appeared=1, disappeared=1, changed=1))
        changed = comp.matching(query="before.exe", kind="changed")
        self.assertEqual(len(changed), 1)
        self.assertEqual(changed[0]["before"]["state"], "LISTEN")
        self.assertEqual(comp.matching(query="AFTER.EXE", kind="changed"), changed)
        self.assertEqual(len(comp.matching(protocol="UDP")), 1)
        self.assertEqual(len(comp.matching(include_wildcard=False)), 2)
        report["baseline"]["rows"].clear()
        self.assertEqual(len(comp.report()["baseline"]["rows"]), 2)
        updated["process"] = "MUTATED"
        self.assertEqual(comp.report()["after"]["rows"][0]["process"], "after.exe")
        comp.capture("A", b)
        self.assertFalse(comp.report()["complete"])
        self.assertEqual(comp.report()["changes"], [])
        comp.clear()
        self.assertIsNone(comp.report())

    def test_snapshot_grouping_and_import(self):
        from loopback_diag import SnapshotComparison, group_changes, MAX_IMPORT_ROWS
        row = dict(protocol="TCP", family="IPv4", local="127.0.0.1:12345",
                   remote="", scope="loopback", pid=8, state="LISTEN", process="demo.exe")
        peer = dict(row, local="127.0.0.2:12345")
        v6 = dict(row, family="IPv6", local="[::1]:12345")
        gone = dict(row, protocol="UDP", state="BOUND", pid=None, process="")
        a = dict(rows=[row, gone], observed_at="2026-01-01T12:00:00+00:00")
        b = dict(rows=[dict(row, state="ESTABLISHED"), peer, v6],
                 observed_at="2026-01-01T12:01:00+00:00")
        comp = SnapshotComparison()
        comp.capture("A", a)
        comp.capture("B", b)
        report = comp.report()
        process = report["groups_by_process"]
        self.assertEqual([(g["pid"], g["total"]) for g in process], [(8, 3), (None, 1)])
        port = report["groups_by_port"]
        self.assertEqual(sum(g["total"] for g in port), 4)
        tcp4 = next(g for g in port if g["protocol"] == "TCP" and g["family"] == "IPv4")
        self.assertEqual((tcp4["port"], tcp4["appeared"], tcp4["changed"]), (12345, 1, 1))
        self.assertEqual(group_changes(comp.matching(kind="appeared"), "process")[0]["total"], 2)
        report["changes"] = []
        report["counts"] = {"appeared": 9000}
        report["groups_by_process"] = []
        imported = SnapshotComparison()
        imported.load_document({"comparison": report})
        self.assertEqual(imported.report()["counts"], comp.report()["counts"])
        self.assertEqual(imported.report()["groups_by_process"], process)
        original = imported.report()
        for invalid in ([], {"baseline": a, "after": {"rows": []}}, {"rows": []},
                        dict(a, rows=[dict(row, pid=True)]), dict(a, rows=[dict(row, scope="other")]),
                        dict(a, rows=[dict(row, process="bad\x00name")]),
                        dict(a, rows=[row] * (MAX_IMPORT_ROWS + 1))):
            with self.subTest(kind=type(invalid).__name__):
                with self.assertRaises(ValueError):
                    imported.load_document(invalid)
                self.assertEqual(imported.report(), original)
        imported.load_document(a)
        self.assertFalse(imported.report()["complete"])
        self.assertEqual(len(imported.report()["baseline"]["rows"]), 2)
        with self.assertRaises(ValueError):
            group_changes([], "unknown")

    def test_observation_session_limits_and_gaps(self):
        from loopback_session import ObservationSession
        row = dict(protocol="TCP", family="IPv4", local="127.0.0.1:12000",
                   remote="", scope="loopback", pid=7, state="LISTEN", process="lab.exe")
        a = dict(rows=[row], observed_at="2026-01-01T12:00:00+00:00")
        b = dict(rows=[dict(row, state="CLOSE_WAIT"), dict(row, local="127.0.0.1:12001")],
                 observed_at="2026-01-01T12:00:02+00:00")
        c = dict(rows=[], observed_at="2026-01-01T12:00:03+00:00")
        session = ObservationSession(sample_limit=4, event_limit=2)
        self.assertIsNone(session.report())
        self.assertIsNone(session.record(a))
        with self.assertRaises(ValueError):
            session.start(2)
        session.start(1)
        with self.assertRaises(ValueError):
            session.start(1)
        with self.assertRaises(ValueError):
            session.clear()
        first = session.record(a)
        self.assertEqual((first["rows"], first["tcp"], first["appeared"]), (1, 1, 0))
        a["rows"][0]["state"] = "MUTATED"
        session.record(error="access denied")
        sample = session.record(b)
        self.assertEqual(sample["gap_errors"], 1)
        self.assertEqual(sample["previous_observed_at"], first["observed_at"])
        self.assertEqual((sample["appeared"], sample["changed"]), (1, 1))
        changed = next(e for e in session.events_for(3) if e["kind"] == "changed")
        self.assertEqual(changed["before"]["state"], "LISTEN")
        session.record(c)
        self.assertFalse(session.running)
        report = session.report()
        self.assertEqual(report["stop_reason"], "sample_limit")
        self.assertEqual(report["counts"], dict(appeared=1, changed=1, disappeared=2))
        self.assertEqual(report["errors"], 1)
        self.assertEqual(report["dropped_events"], 2)
        self.assertEqual(len(report["events"]), 2)
        self.assertEqual(len(report["samples"]), 4)
        self.assertTrue(all(e["sample_index"] == 4 for e in report["events"]))
        self.assertIsNone(session.record(b))
        report["samples"].clear()
        self.assertEqual(len(session.report()["samples"]), 4)
        session.clear()
        self.assertIsNone(session.report())
        session.start()
        session.stop()
        self.assertEqual(session.report()["stop_reason"], "manual")

    def test_observation_markers_graph_and_csv(self):
        import csv
        import io
        import json
        import tempfile
        import zipfile
        from pathlib import Path
        from loopback_session import ObservationSession, series_segments
        from loopback_session_export import export_csv_zip
        row = dict(protocol="UDP", family="IPv4", local="127.0.0.1:12000",
                   remote="", scope="loopback", pid=7, state="BOUND", process="=untrusted")
        a = dict(rows=[row], observed_at="2026-01-01T12:00:00+00:00")
        b = dict(rows=[], observed_at="2026-01-01T12:00:02+00:00")
        session = ObservationSession(marker_limit=2)
        with self.assertRaises(ValueError):
            session.add_marker("before")
        session.start()
        for label in (" ", "x"*121, "bad\x00label"):
            with self.assertRaises(ValueError):
                session.add_marker(label)
        first = session.add_marker("  =manual  ")
        self.assertEqual(first["label"], "=manual")
        self.assertIsNone(first["previous_sample_index"])
        session.record(a)
        second = session.add_marker("Odłączono")
        self.assertEqual(second["previous_sample_index"], 1)
        with self.assertRaises(ValueError):
            session.add_marker("third")
        session.record(error="read failed")
        session.record(b)
        session.record(a)
        self.assertEqual([len(x) for x in series_segments(session.samples, "udp")], [1, 2])
        self.assertEqual([len(x) for x in series_segments(session.samples, "appeared")], [1])
        session.stop()
        report = session.report()
        with self.assertRaises(ValueError):
            session.add_marker("after stop")
        self.assertEqual(len(report["markers"]), 2)
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "session.zip"
            export_csv_zip(target, report)
            with zipfile.ZipFile(target) as z:
                self.assertEqual(set(z.namelist()), {"timeline.csv", "changes.csv", "markers.csv", "summary.json"})
                def rows(name):
                    return list(csv.DictReader(io.StringIO(z.read(name).decode("utf-8-sig")), delimiter=";"))
                self.assertEqual(len(rows("timeline.csv")), 4)
                self.assertEqual(len(rows("changes.csv")), 2)
                self.assertEqual(rows("markers.csv")[0]["label"], "'=manual")
                self.assertEqual(rows("markers.csv")[1]["label"], "Odłączono")
                self.assertEqual(rows("changes.csv")[0]["before_process"], "'=untrusted")
                self.assertEqual(json.loads(z.read("summary.json"))["errors"], 1)
            self.assertEqual([p.name for p in Path(tmp).iterdir()], ["session.zip"])
        session.clear()
        self.assertEqual(session.markers, [])

    def test_isolated_tcp_udp_self_tests(self):
        from loopback_diag import self_test_all
        reports = self_test_all()
        self.assertEqual(len(reports), 4)
        for row in reports:
            with self.subTest(ip=row["family"], protocol=row["protocol"]):
                if row["family"] == "IPv6" and row["status"] == "unavailable":
                    self.assertIsNone(row["port"])
                    continue
                self.assertEqual(row["status"], "pass", row)
                self.assertIn(row["address"], ("127.0.0.1", "::1"))
                self.assertGreater(row["port"], 0)
                self.assertGreaterEqual(row["elapsed_ms"], 0)


    def test_lab_state_and_errors(self):
        from lab_simulator import LabState
        s = LabState()
        self.assertEqual(s.handle(b"LAB:NEXT\n"), b"LAB:ERROR NOT_ACTIVE\n")
        self.assertEqual(s.handle(b"LAB:START\n"), b"LAB:ACTIVE\n")
        self.assertEqual(s.handle(b"LAB:NEXT\n"), b"LAB:VALUE 1\n")
        self.assertEqual(s.handle(b"LAB:NEXT\n"), b"LAB:VALUE 2\n")
        self.assertEqual(s.handle(b"private example\n"), b"LAB:ERROR INVALID_COMMAND\n")
        report = s.snapshot()
        self.assertEqual((report["state"], report["sequence"], report["requests"], report["errors"]), ("ACTIVE", 2, 5, 2))
        self.assertEqual(report["events"][-1]["command"], "INVALID")
        self.assertNotIn("private example", str(report))
        self.assertEqual(s.handle(b"LAB:RESET\n"), b"LAB:RESET OK\n")
        self.assertEqual(s.snapshot()["sequence"], 0)
        self.assertEqual(s.snapshot()["state"], "IDLE")

    def test_lab_server_tcp_udp(self):
        from lab_simulator import LabServer
        import socket
        for protocol in ("TCP", "UDP"):
            with self.subTest(protocol=protocol):
                lab = LabServer(protocol=protocol, delay_ms=0)
                try:
                    host, port = lab.start()[:2]
                    self.assertEqual(host, "127.0.0.1")
                    self.assertGreater(port, 0)
                    self.assertEqual(lab.request("PING"), "LAB:PONG")
                    self.assertEqual(lab.request("START"), "LAB:ACTIVE")
                    self.assertEqual(lab.request("NEXT"), "LAB:VALUE 1")
                    self.assertEqual(lab.request("STOP"), "LAB:IDLE")
                    self.assertEqual(lab.request("NEXT"), "LAB:ERROR NOT_ACTIVE")
                    self.assertEqual(lab.state.snapshot()["requests"], 5)
                    with self.assertRaises(ValueError):
                        lab.request("OTHER")
                    self.assertTrue(lab.running)
                finally:
                    lab.close()
                self.assertFalse(lab.running)
                with self.assertRaises(RuntimeError):
                    lab.request("PING")

    def test_lab_delay_and_lifecycle(self):
        from lab_simulator import LabServer
        import time
        with self.assertRaises(ValueError):
            LabServer(delay_ms=2001)
        server = LabServer(delay_ms=80)
        try:
            server.start()
            start = time.monotonic()
            self.assertEqual(server.request("PING"), "LAB:PONG")
            self.assertGreaterEqual(time.monotonic() - start, .06)
        finally:
            server.close()
        self.assertFalse(server.running)
        with self.assertRaises(RuntimeError):
            server.start()


    def test_lab_scenario_roundtrip_and_validation(self):
        from dataclasses import replace
        from lab_scenario import demo, Scenario, Step
        with TemporaryDirectory() as folder:
            path = Path(folder) / "scenario.json"
            profile = replace(demo(), protocol="UDP", delay_ms=0, repeats=2)
            profile.save(path)
            self.assertEqual(Scenario.load(path), profile)
            invalid = profile.to_dict()
            invalid["steps"][0]["command"] = "UNKNOWN"
            with self.assertRaises(ValueError):
                Scenario.from_dict(invalid)
            invalid = profile.to_dict()
            invalid["unexpected"] = "x"
            with self.assertRaises(ValueError):
                Scenario.from_dict(invalid)
            with self.assertRaises(ValueError):
                replace(profile, repeats=6).validate()
            with self.assertRaises(ValueError):
                replace(profile, steps=(Step("PING", "unexpected"),)).validate()
            with self.assertRaises(ValueError):
                replace(profile, steps=(Step("PING", "LAB:PONG"),)*64, repeats=3).validate()
            path.write_bytes(b"x"*65537)
            with self.assertRaises(ValueError):
                Scenario.load(path)

    def test_lab_scenario_real_run(self):
        from dataclasses import replace
        from threading import Event
        from lab_simulator import LabServer
        from lab_scenario import demo, run
        profile = replace(demo(), protocol="UDP", delay_ms=0, repeats=2)
        server = LabServer(protocol="UDP", delay_ms=0)
        try:
            server.start()
            result = run(server, profile, Event())
            self.assertTrue(result["success"], result)
            self.assertEqual((result["passed"], result["planned"], result["failed"]), (16, 16, 0))
            self.assertEqual(server.state.snapshot()["errors"], 2)
            self.assertEqual(server.state.snapshot()["sequence"], 2)
            self.assertEqual(result["rows"][8]["repetition"], 2)
            self.assertEqual(result["scenario"], profile.to_dict())
            self.assertTrue(all(row["elapsed_ms"] >= 0 for row in result["rows"]))
        finally:
            server.close()

    def test_lab_scenario_mismatch_and_cancel(self):
        from dataclasses import replace
        from threading import Event
        from lab_simulator import LabServer
        from lab_scenario import demo, run, Step
        server = LabServer(delay_ms=0)
        profile = replace(demo(), delay_ms=0, steps=(Step("STATUS", "LAB:STATUS ACTIVE"),))
        try:
            server.start()
            result = run(server, profile, Event())
            self.assertFalse(result["success"])
            self.assertEqual(result["failed"], 1)
            self.assertEqual(result["rows"][0]["actual"], "LAB:STATUS IDLE")
            stop = Event()
            stop.set()
            cancelled = run(server, profile, stop)
            self.assertTrue(cancelled["cancelled"])
            self.assertEqual(cancelled["completed"], 0)
            with self.assertRaises(ValueError):
                run(server, replace(profile, protocol="UDP"), Event())
        finally:
            server.close()


    def test_scenario_draft_edit_and_apply(self):
        from lab_scenario import demo, ScenarioDraft, Step
        original = demo()
        draft = ScenarioDraft(original)
        index = draft.add("PING", "LAB:PONG", after=0)
        self.assertEqual(index, 1)
        self.assertEqual(draft.steps[1], Step("PING", "LAB:PONG"))
        self.assertEqual(draft.move(1, -1), 0)
        self.assertEqual(draft.steps[0], Step("PING", "LAB:PONG"))
        self.assertEqual(draft.duplicate(0), 1)
        self.assertEqual(draft.update(1, "STATUS", "LAB:STATUS IDLE"), 1)
        self.assertEqual(draft.remove(1), 1)
        result = draft.apply("  Moje LAB  ", 2)
        self.assertEqual((result.name, result.repeats, len(result.steps)), ("Moje LAB", 2, 9))
        self.assertEqual(result.steps[0], Step("PING", "LAB:PONG"))
        self.assertEqual(len(original.steps), 8)
        self.assertEqual(original.steps[0], Step("RESET", "LAB:RESET OK"))

    def test_scenario_draft_validation(self):
        from dataclasses import replace
        from lab_scenario import demo, ScenarioDraft, Step
        original = demo()
        draft = ScenarioDraft(original)
        with self.assertRaises(ValueError):
            draft.add("PING", "wrong")
        with self.assertRaises(ValueError):
            draft.update(-1, "PING", "LAB:PONG")
        with self.assertRaises(ValueError):
            draft.move(0, 2)
        self.assertEqual(draft.move(0, -1), 0)
        self.assertEqual(draft.move(len(draft.steps)-1, 1), len(draft.steps)-1)
        with self.assertRaises(ValueError):
            draft.apply("", 1)
        with self.assertRaises(ValueError):
            draft.apply("Test", 6)
        while draft.steps:
            draft.remove(0)
        with self.assertRaises(ValueError):
            draft.apply("Empty", 1)
        full = ScenarioDraft(replace(original, steps=(Step("PING", "LAB:PONG"),)*64))
        with self.assertRaises(ValueError):
            full.duplicate(0)
        with self.assertRaises(ValueError):
            full.apply("Too many", 3)


    def test_lab_presets_are_independent(self):
        from dataclasses import replace
        from threading import Event
        from lab_scenario import presets, run
        from lab_simulator import LabServer
        self.assertEqual(len(presets()), 4)
        server = LabServer(protocol="UDP", delay_ms=0)
        try:
            server.start()
            for preset in presets():
                profile = replace(preset, protocol="UDP", delay_ms=0)
                with self.subTest(name=profile.name):
                    report = run(server, profile, Event())
                    self.assertTrue(report["success"], report)
                    self.assertEqual(report["passed"], len(profile.steps))
        finally:
            server.close()

    def test_lab_history_compare_and_export(self):
        from copy import deepcopy
        import csv
        import json
        from dataclasses import replace
        from threading import Event
        from lab_scenario import demo, run, Step
        from lab_simulator import LabServer
        from lab_history import RunHistory, compare
        server = LabServer(delay_ms=0)
        profile = replace(demo(), name="=formula", delay_ms=0, steps=(Step("PING", "LAB:PONG"),))
        try:
            server.start()
            a = run(server, profile, Event())
        finally:
            server.close()
        b = deepcopy(a)
        b["rows"][0]["elapsed_ms"] = a["rows"][0]["elapsed_ms"] + 10
        comparison = compare(a, b)
        self.assertTrue(comparison["comparable"])
        self.assertAlmostEqual(comparison["delta_mean_ms"], 10, places=2)
        partial = deepcopy(b)
        partial["completed"] = 0
        self.assertFalse(compare(a, partial)["comparable"])
        other = deepcopy(b)
        other["scenario"]["steps"][0]["command"] = "STATUS"
        self.assertFalse(compare(a, other)["same_steps"])
        history = RunHistory(limit=2)
        history.add(a)
        history.add(b)
        history.add(partial)
        self.assertEqual((len(history.items), history.dropped), (2, 1))
        self.assertEqual([r["run_id"] for r in history.items], [2, 3])
        b["name"] = "changed outside"
        self.assertEqual(history.items[0]["name"], "=formula")
        with TemporaryDirectory() as folder:
            jp = Path(folder) / "runs.json"
            cp = Path(folder) / "runs.csv"
            history.export_json(jp)
            history.export_csv(cp)
            self.assertEqual(len(json.loads(jp.read_text(encoding="utf8"))["runs"]), 2)
            with cp.open(encoding="utf-8-sig", newline="") as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[0]["scenario"], "'=formula")
            self.assertEqual(rows[0]["command"], "PING")


    def test_lab_persistent_history_reopen_toggle_and_retention(self):
        from dataclasses import replace
        from threading import Event
        from lab_scenario import demo, run, Step
        from lab_simulator import LabServer
        from lab_storage import PersistentHistory
        server = LabServer(delay_ms=0)
        profile = replace(demo(), delay_ms=0, steps=(Step("PING", "LAB:PONG"),))
        try:
            server.start()
            report = run(server, profile, Event())
        finally:
            server.close()
        with TemporaryDirectory() as folder:
            path = Path(folder) / "history.sqlite3"
            a = PersistentHistory(path, limit=2)
            self.assertTrue(a.enabled, a.status)
            a.add(report)
            self.assertEqual(len(a.items), 1)
            b = PersistentHistory(path, limit=2)
            self.assertTrue(b.enabled, b.status)
            self.assertEqual([r["run_id"] for r in b.items], [1])
            self.assertFalse(b.set_enabled(False))
            b.add(report)
            self.assertEqual(len(b.items), 2)
            c = PersistentHistory(path, limit=2)
            self.assertFalse(c.enabled, c.status)
            self.assertEqual(len(c.items), 1)
            self.assertTrue(b.set_enabled(True), b.status)
            self.assertEqual([r["run_id"] for r in b.items], [1, 2])
            b.add(report)
            d = PersistentHistory(path, limit=2)
            self.assertTrue(d.enabled, d.status)
            self.assertEqual([r["run_id"] for r in d.items], [2, 3])
            self.assertEqual(d.dropped, 1)

    def test_lab_persistent_history_concurrent_instances(self):
        from dataclasses import replace
        from threading import Event
        from lab_scenario import demo, run, Step
        from lab_simulator import LabServer
        from lab_storage import PersistentHistory
        server = LabServer(delay_ms=0)
        try:
            server.start()
            report = run(server, replace(demo(), delay_ms=0, steps=(Step("PING", "LAB:PONG"),)), Event())
        finally:
            server.close()
        with TemporaryDirectory() as folder:
            path = Path(folder) / "history.sqlite3"
            a, b = PersistentHistory(path), PersistentHistory(path)
            a.add(report)
            b.add(report)
            self.assertEqual([r["run_id"] for r in PersistentHistory(path).items], [1, 2])

    def test_lab_persistent_history_corrupt_fallback(self):
        from lab_storage import PersistentHistory
        from dataclasses import replace
        from threading import Event
        from lab_scenario import demo, run, Step
        from lab_simulator import LabServer
        server = LabServer(delay_ms=0)
        try:
            server.start()
            report = run(server, replace(demo(), delay_ms=0, steps=(Step("PING", "LAB:PONG"),)), Event())
        finally:
            server.close()
        with TemporaryDirectory() as folder:
            path = Path(folder) / "corrupt.sqlite3"
            data = b"not a sqlite database"
            path.write_bytes(data)
            history = PersistentHistory(path)
            self.assertFalse(history.enabled)
            self.assertIn("Błąd bazy", history.status)
            history.add(report)
            self.assertEqual(len(history.items), 1)
            self.assertIn("Błąd bazy", history.status)
            self.assertEqual(path.read_bytes(), data)
