import struct
import tempfile
import unittest
from pathlib import Path
import network


class PcapValidationTests(unittest.TestCase):
    def test_invalid_record_metadata(self):
        for usec, original in [(1000000, 27), (0, 26)]:
            with self.subTest(usec=usec, original=original):
                packet = bytearray(27)
                struct.pack_into("<H", packet, 0, 27)
                with tempfile.TemporaryDirectory() as folder:
                    path = Path(folder) / "synthetic.pcap"
                    path.write_bytes(network.pcap_header(249) +
                                     struct.pack("<IIII", 1, usec, 27, original) + packet)
                    with self.assertRaises(ValueError):
                        network.verify(path)
                    with self.assertRaises(ValueError):
                        network.analyze_usb(path)

    def test_short_capture_and_failed_completion(self):
        def record(ep, payload, missing=0, status=0):
            data = bytearray(27)
            struct.pack_into("<H", data, 0, 27)
            struct.pack_into("<I", data, 10, status)
            data[16] = 1
            struct.pack_into("<BBI", data, 21, ep, 3, len(payload) + missing)
            data.extend(payload)
            return struct.pack("<IIII", 1, 999999, len(data), len(data)+missing) + data

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "short.pcap"
            path.write_bytes(network.pcap_header(249) + record(129, b"abc", 5)
                             + record(1, b"ping") + record(129, b"", status=0xc0000001))
            self.assertEqual(network.verify(path), (3, 1))
            stats = network.usb_summary(path)
            self.assertEqual((stats["rx"], stats["tx"]), (3, 4))
            self.assertEqual(stats["errors"], 1)
            self.assertEqual(stats["failed_completions"], [
                dict(record=3, elapsed_us=0, device="0:0", endpoint="0x81", status="0xC0000001")])
            self.assertEqual(stats["endpoints"]["0x81"]["packets"], 2)
            self.assertEqual(network.usb_summary(path, endpoint=1)["rx"], 0)
            self.assertIn("skrócone 1", network.analyze_usb(path))

    def test_capture_timing_and_event_limit(self):
        def packet(t, ep):
            data = bytearray(27)
            struct.pack_into("<H", data, 0, 27)
            struct.pack_into("<I", data, 10, 0xc0000011)
            data[16], data[21] = 1, ep
            return struct.pack("<IIII", *divmod(t, 1000000), 27, 27) + data

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "clock.pcap"
            path.write_bytes(network.pcap_header(249) + packet(999999, 2) + packet(1000001, 129)
                             + packet(1000000, 2) + packet(58992608, 129) * 260)
            stats = network.usb_summary(path)
            self.assertEqual(stats["timestamp_regressions"], 1)
            self.assertEqual(stats["longest_gap"], dict(start_record=3, end_record=4, gap_us=57992608))
            self.assertEqual(stats["errors"], 263)
            self.assertEqual(len(stats["failed_completions"]), 256)
            filtered = network.usb_summary(path, endpoint=129)
            self.assertEqual(filtered["failed_completions"][0]["elapsed_us"], 2)
            self.assertEqual(filtered["longest_gap"]["start_record"], 2)
            self.assertIsNone(network.usb_summary(path, endpoint=3)["longest_gap"])

    def test_timeline_audit_and_legacy_events(self):
        import json
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "trace.pcap"
            data = bytearray(27)
            struct.pack_into("<H", data, 0, 27)
            struct.pack_into("<I", data, 10, 0xc0000011)
            data[16], data[21] = 1, 129
            path.write_bytes(network.pcap_header(249) + b"".join(
                struct.pack("<IIII", 1, t, 27, 27) + data for t in (2, 1, 4)))

            def audit(saved):
                path.with_suffix(".json").write_text(json.dumps(saved), encoding="utf8")
                return network.audit_usb(path)[1]

            stats = network.usb_summary(path)
            self.assertIn("zgodne", audit(stats))
            for field, value in (("status", "0xC0010000"), ("elapsed_us", 0), ("record", 5),
                                 ("device", "1:2"), ("endpoint", "0x01")):
                events = stats["failed_completions"].copy()
                events[1] = dict(events[1], **{field:value})
                self.assertIn("zdarzenie 2 " + field, audit(dict(stats, failed_completions=events)))
            self.assertIn("gap_us", audit(dict(stats, longest_gap=dict(stats["longest_gap"], gap_us=4))))
            self.assertIn("tylko w PCAP", audit(dict(stats, longest_gap=None)))
            self.assertIn("timestamp_regressions", audit(dict(stats, timestamp_regressions=0)))
            self.assertIn("3 / 0", audit(dict(stats, failed_completions=[])))
            del stats["longest_gap"], stats["timestamp_regressions"]
            for entry in stats["failed_completions"]:
                del entry["elapsed_us"]
            self.assertIn("zgodne", audit(stats))
            stats["failed_completions"][0]["status"] = "0xC0010000"
            self.assertIn("status", audit(stats))

    def test_invalid_timeline_metadata(self):
        import json
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "trace.pcap"
            path.write_bytes(network.pcap_header(249))
            stats = network.usb_summary(path)
            event = dict(record=1, device="0:1", endpoint="0x81", status="0xC0000011", elapsed_us=0)
            for change in (dict(longest_gap={}), dict(timestamp_regressions=False),
                           dict(failed_completions=[event]*257), dict(failed_completions=None),
                           dict(failed_completions=[dict(event, elapsed_us=True)]),
                           dict(failed_completions=[dict(event, status=None)]),
                           dict(failed_completions=[dict(event, endpoint="0xXY")])):
                path.with_suffix(".json").write_text(json.dumps(dict(stats, **change)), encoding="utf8")
                self.assertIn("Niepoprawny", network.audit_usb(path)[1])

    def test_incomplete_stream_and_snaplen(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bad.pcap"
            header = network.pcap_header(249)
            record = struct.pack("<IIII", 0, 0, 27, 27) + b"\x1b" + bytes(26)
            for raw in (header + record[:-1], header + record[:15],
                        header[:16] + struct.pack("<I", 26) + header[20:] + record):
                path.write_bytes(raw)
                for reader in (network.verify, network.analyze_usb):
                    with self.assertRaises(ValueError):
                        reader(path)

    def test_compare_legacy_json_without_overwriting_it(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "capture.pcap"
            packet = bytearray(30)
            struct.pack_into("<H", packet, 0, 27)
            struct.pack_into("<BBI", packet, 21, 129, 3, 3)
            path.write_bytes(network.pcap_header(249) + struct.pack("<IIII", 1, 0, 30, 30) + packet)
            report = path.with_suffix(".json")
            self.assertIn("Brak", network.audit_usb(path)[1])
            source = '{"rx":3,"tx":0,"packets":1,"truncated":0}'
            report.write_text(source, encoding="utf-8-sig")
            stats, result = network.audit_usb(path)
            self.assertIn("zgodne", result)
            self.assertEqual(report.read_text(encoding="utf-8-sig"), source)
            report.write_text(source.replace('"rx":3', '"rx":9'), encoding="utf8")
            self.assertIn("rx", network.audit_usb(path)[1])
            for bad in ("{}", "[]", "{", source.replace('"tx":0', '"tx":false')):
                report.write_text(bad, encoding="utf8")
                self.assertIn("Niepoprawny", network.audit_usb(path)[1])

    def test_endpoint_window(self):
        import tkinter as tk
        from panel import show_usb_stats
        root = tk.Tk()
        self.addCleanup(root.destroy)
        root.withdraw()
        row = dict(rx=3, tx=0, packets=1, truncated=0, errors=0)
        table = show_usb_stats(root, "sample.pcap", dict(row, endpoints={"0x81":row}), "OK")
        self.assertEqual(int(table.set("0x81", "rx")), 3)
        self.assertEqual(int(table.set("total", "packets")), 1)
        multi = dict(row, endpoints={"0x81":row}, by_device={"1:7":{"0x81":row}, "2:7":{"0x81":dict(row, rx=8)}})
        multi.update(errors=1, failed_completions=[
            dict(record=4, elapsed_us=1000002, device="1:7", endpoint="0x81", status="0xC0010000")],
            longest_gap=dict(start_record=3, end_record=4, gap_us=999999))
        filtered = show_usb_stats(root, "multi.pcap", multi, "OK")
        picker = filtered.master.nametowidget("actions.device")
        events = filtered.master.nametowidget("events")
        self.assertEqual(events.set(events.get_children()[0], "time"), "1.000002")
        picker.current(2)
        picker.event_generate("<<ComboboxSelected>>")
        root.update()
        self.assertFalse(events.get_children())
        self.assertEqual(int(filtered.set("total", "rx")), 8)
        long_table = show_usb_stats(root, "sample.pcap", dict(row, endpoints={}), "0x81 rx 1 / 3 • " * 25)
        self.assertEqual(long_table.get_children(), ("total",))

    def test_equal_totals_do_not_hide_endpoint_changes(self):
        import json
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "two.pcap"
            raw = network.pcap_header(249)
            for ep, size in [(129, 1), (130, 3)]:
                data = bytearray(27 + size)
                struct.pack_into("<H", data, 0, 27)
                struct.pack_into("<BBI", data, 21, ep, 3, size)
                raw += struct.pack("<IIII", 1, 0, len(data), len(data)) + data
            path.write_bytes(raw)
            saved = network.usb_summary(path)
            def compare():
                path.with_suffix(".json").write_text(json.dumps(saved), encoding="utf8")
                return network.audit_usb(path)[1]
            self.assertIn("zgodne", compare())
            rows = saved["endpoints"]
            rows["0x81"], rows["0x82"] = rows["0x82"], rows["0x81"]
            self.assertIn("0x81 rx 1 / 3", compare())
            rows["0x83"] = rows.pop("0x82")
            message = compare()
            self.assertIn("0x82 tylko w PCAP", message)
            self.assertIn("0x83 tylko w JSON", message)
            rows["0x81"]["errors"] = False
            self.assertIn("Niepoprawny", compare())
            for invalid in (None, [], {"0xZZ": saved["endpoints"]["0x83"]}, {"0x01": {}}):
                saved["endpoints"] = invalid
                self.assertIn("Niepoprawny", compare())

    def test_device_address_mismatch_and_mixed_capture(self):
        import json
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "devices.pcap"
            raw = network.pcap_header(249)
            for address in (7, 9):
                packet = bytearray(27)
                struct.pack_into("<H", packet, 0, 27)
                struct.pack_into("<HHBBI", packet, 17, 1, address, 129, 3, 0)
                raw += struct.pack("<IIII", 1, 0, 27, 27) + packet
                path.write_bytes(raw)
                saved = network.usb_summary(path)
                saved["address"] = 8
                path.with_suffix(".json").write_text(json.dumps(saved), encoding="utf8")
                self.assertIn("adres USB", network.audit_usb(path)[1])
            self.assertEqual(saved["devices"], ["1:7", "1:9"])
            self.assertIn("wielu", network.audit_usb(path)[1])

    def test_export_counters_only_and_refuse_overwrite(self):
        import csv
        import json
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "stats.json"
            row = dict(rx=5, tx=0, packets=1, truncated=0, errors=0)
            stats = dict(row, endpoints={"0x81":row}, devices=["1:7"])
            network.export_usb(path, stats, "OK")
            self.assertEqual(json.loads(path.read_text(encoding="utf8"))["endpoints"]["0x81"], row)
            with self.assertRaises(FileExistsError):
                network.export_usb(path, stats, "changed")
            self.assertEqual(json.loads(path.read_text(encoding="utf8"))["comparison"], "OK")
            target = path.with_suffix(".csv")
            network.export_usb(target, stats, "OK")
            with target.open(encoding="utf-8-sig", newline="") as stream:
                records = list(csv.DictReader(stream, delimiter=";"))
            self.assertEqual([(r["endpoint"], r["rx"]) for r in records], [("TOTAL","5"),("0x81","5")])
            with self.assertRaises(ValueError):
                network.export_usb(path.with_suffix(".pcap"), stats, "OK")

    def test_same_endpoint_on_two_buses(self):
        import csv
        import json
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "mixed.pcap"
            raw = network.pcap_header(249)
            for bus, size in [(1, 2), (2, 5)]:
                packet = bytearray(27 + size)
                struct.pack_into("<H", packet, 0, 27)
                struct.pack_into("<HHBBI", packet, 17, bus, 7, 129, 3, size)
                raw += struct.pack("<IIII", 1, 0, len(packet), len(packet)) + packet
            path.write_bytes(raw)
            stats = network.usb_summary(path)
            self.assertEqual(stats["endpoints"]["0x81"]["rx"], 7)
            rows = stats["by_device"]
            self.assertEqual(rows["1:7"]["0x81"]["rx"], 2)
            self.assertEqual(rows["2:7"]["0x81"]["rx"], 5)
            report = path.with_suffix(".json")
            network.export_usb(report, stats, "OK")
            self.assertIn("zgodne", network.audit_usb(path)[1])
            target = path.with_suffix(".csv")
            network.export_usb(target, stats, "OK")
            with target.open(encoding="utf-8-sig", newline="") as stream:
                data = list(csv.DictReader(stream, delimiter=";"))
            self.assertEqual([(r["bus"], r["address"], r["rx"]) for r in data[1:]],
                             [("1", "7", "2"), ("2", "7", "5")])
            rows["1:7"], rows["2:7"] = rows["2:7"], rows["1:7"]
            report.write_text(json.dumps(stats), encoding="utf8")
            self.assertIn("1:7 0x81 rx 2 / 5", network.audit_usb(path)[1])
            stats.pop("by_device")
            stats["devices"] = ["3:7"]
            report.write_text(json.dumps(stats), encoding="utf8")
            self.assertIn("3:7 tylko w JSON", network.audit_usb(path)[1])
