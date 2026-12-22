import threading
import unittest

from winkeyer import WinKeyer, WinKeyerError


class FakeSerial:
    def __init__(self, **options):
        self.options = options
        self.input = bytearray(b"\x1f")
        self.writes = []
        self.closed = False
        self.short = False
        self.failure = None

    @property
    def in_waiting(self):
        if self.failure:
            raise OSError(self.failure)
        return len(self.input)

    def read(self, size):
        data = bytes(self.input[:size])
        del self.input[:size]
        return data

    def write(self, data):
        self.writes.append(data)
        if self.failure:
            raise OSError(self.failure)
        return len(data) - 1 if self.short else len(data)

    def close(self):
        self.closed = True


class WinKeyerTests(unittest.TestCase):
    def setUp(self):
        self.serial = None

        def factory(**options):
            self.serial = FakeSerial(**options)
            return self.serial

        self.keyer = WinKeyer("fake", serial_factory=factory)
        self.keyer.connect()

    def test_open_status_speed_and_close(self):
        self.assertEqual(self.serial.options["baudrate"], 1200)
        self.assertEqual(self.serial.options["stopbits"], 2)
        self.assertEqual(self.serial.writes, [b"\x00\x02", b"\x0a", b"\x02\x14"])
        self.assertEqual(self.keyer.status()["firmware"], 31)
        self.keyer.set_speed(25)
        self.assertEqual(self.serial.writes[-1], b"\x02\x19")
        self.keyer.close()
        self.assertTrue(self.serial.closed)
        self.assertEqual(self.serial.writes[-1], b"\x00\x03")

    def test_multiple_sends_need_no_manual_confirmation(self):
        self.keyer.send("CQ")
        self.keyer.send("DE TEST")
        self.assertEqual(self.serial.writes[-2:], [b"CQ", b"DE TEST"])

    def test_uncertainty_stop_and_unsolicited_status(self):
        self.keyer.send("cq 1")
        self.assertEqual(self.serial.writes[-1], b"CQ 1")
        self.serial.input.extend(b"\x80\xc4\xc0A")
        self.assertEqual(self.keyer.status()["device_status"], 0xc0)
        self.assertTrue(self.keyer.status()["uncertain"])
        self.keyer.stop()
        self.assertEqual(self.serial.writes[-1], b"\x0a")
        self.keyer.send("CQ")

    def test_invalid_input_never_written(self):
        for text in ("", "x" * 33, "\x00", "é", "x\n", "["):
            with self.subTest(text=text), self.assertRaises(ValueError):
                self.keyer.send(text)
        for speed in (True, 4, 100, 1.5):
            with self.subTest(speed=speed), self.assertRaises(ValueError):
                self.keyer.set_speed(speed)
        self.assertEqual(len(self.serial.writes), 3)

    def test_partial_write_disconnects_without_retry(self):
        self.serial.short = True
        with self.assertRaises(WinKeyerError):
            self.keyer.send("CQ")
        self.assertTrue(self.serial.closed)
        self.assertEqual(self.serial.writes.count(b"CQ"), 1)
        self.assertTrue(self.keyer.status()["uncertain"])
        self.assertFalse(self.keyer.status()["connected"])

    def test_read_failure_and_reconnect_stay_uncertain(self):
        self.serial.failure = "unplugged"
        with self.assertRaises(WinKeyerError):
            self.keyer.status()
        self.assertIn("unplugged", self.keyer.status()["error"])
        self.keyer.connect()
        self.assertTrue(self.keyer.status()["uncertain"])

    def test_missing_firmware_reply_fails_closed(self):
        def factory(**options):
            self.serial = FakeSerial(**options)
            self.serial.input.clear()
            return self.serial

        other = WinKeyer("fake", serial_factory=factory)
        with self.assertRaises(WinKeyerError):
            other.connect()
        self.assertTrue(self.serial.closed)
        self.assertFalse(other.status()["connected"])

    def test_concurrent_sends_are_serialized(self):
        barrier = threading.Barrier(3)
        results = []

        def send():
            barrier.wait()
            try:
                self.keyer.send("CQ")
                results.append("sent")
            except WinKeyerError:
                results.append("rejected")

        threads = [threading.Thread(target=send) for _ in range(2)]
        for thread in threads:
            thread.start()
        barrier.wait()
        for thread in threads:
            thread.join()
        self.assertCountEqual(results, ["sent", "sent"])
        self.assertEqual(self.serial.writes.count(b"CQ"), 2)

    def test_queue_limit_and_status_flow_control(self):
        self.keyer.send("A" * 32)
        self.keyer.send("B" * 32)
        with self.assertRaisesRegex(WinKeyerError, "queue limit"):
            self.keyer.send("C")
        self.serial.input.extend(b"\xc5")
        with self.assertRaisesRegex(WinKeyerError, "buffer is full"):
            self.keyer.send("C")
        self.serial.input.extend(b"\xc4\xc0")
        self.keyer.send("C")
        self.assertEqual(self.serial.writes[-1], b"C")

    def test_idle_without_busy_does_not_reset_queue(self):
        self.keyer.send("A" * 32)
        self.keyer.send("B" * 32)
        self.serial.input.extend(b"\xc0\xc8")
        with self.assertRaisesRegex(WinKeyerError, "queue limit"):
            self.keyer.send("C")
        self.keyer.stop()
        self.keyer.send("C")


if __name__ == "__main__":
    unittest.main()