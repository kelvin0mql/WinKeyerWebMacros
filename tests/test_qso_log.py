import unittest
from unittest.mock import patch

from qso_log import build_record, send_record


class LoggingTests(unittest.TestCase):
    def test_record(self):
        record = build_record({"call": "k1abc", "band": "20m", "start": "2026-01-02T03:04:05Z", "end": "2026-01-02T03:05:06Z", "exchange_sent": "1D EMA"})
        for token in (b"<EOH>", b"<CALL:5>K1ABC", b"<TIME_ON:6>030405", b"<STX_STRING:6>1D EMA", b"<EOR>"):
            self.assertIn(token, record)

    def test_invalid_input(self):
        for fields in ({}, {"call": "X", "band": "20m", "name": "x\n"}, {"call": "x", "frequency": "abc"}, {"call": "x", "band": "20m", "start": "2026-01-01T10:00"}):
            with self.assertRaises(ValueError):
                build_record(fields)

    def test_frequency_fallback_and_override(self):
        frequencies = {"160m": "1.800", "80m": "3.525", "60m": "5.332",
                       "40m": "7.025", "30m": "10.100", "20m": "14.025",
                       "17m": "18.068", "15m": "21.025", "12m": "24.890",
                       "10m": "28.000", "6m": "50.000", "2m": "144.000",
                       "70cm": "420.000"}
        for band, frequency in frequencies.items():
            with self.subTest(band=band):
                self.assertIn(f"<FREQ:{len(frequency)}>{frequency}".encode(), build_record({"call": "T3ST", "band": band}))
        self.assertIn(b"<FREQ:6>14.030", build_record({"call": "T3ST", "band": "20m", "frequency": "14.030"}))
        with self.assertRaises(ValueError):
            build_record({"call": "T3ST", "band": "unknown"})

    @patch("qso_log.socket.socket")
    def test_udp(self, socket):
        sock = socket.return_value.__enter__.return_value
        sock.sendto.side_effect = lambda data, addr: len(data)
        send_record({"call": "K1ABC", "band": "20m"})
        self.assertEqual(sock.sendto.call_args.args[1], ("127.0.0.1", 2333))


if __name__ == "__main__":
    unittest.main()