import tempfile
import threading
import unittest
from pathlib import Path
import video


class CameraTest(unittest.TestCase):
    def test_device(self):
        self.assertEqual(video.identity(r"\\?\usb#vid_aaaa&pid_bbbb#77#{abc}\global"),
                         r"usb\vid_aaaa&pid_bbbb\77")

    def test_record_disconnect_play(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/"record.avi"
            frames = []
            stop = threading.Event()
            total, error = video.record("--test", path, stop, lambda f,n: frames.append(n))
            self.assertGreaterEqual(total, 2)
            self.assertFalse(error)
            colors = []
            video.play(path, stop, lambda f,n: colors.append(int(f[0,0,2])), False, False)
            self.assertEqual(len(colors), total)
            self.assertGreater(colors[-1], colors[0]+100)
            def preview(frame, n):
                colors.append(n)
                if len(colors) > 2*total:
                    stop.set()
            video.play(path, stop, preview, True, False)
            self.assertTrue(stop.is_set())
