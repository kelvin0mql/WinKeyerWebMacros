"""WinKeyer serial interface; no hardware is opened on import.

WK3 reference: https://www.k1elsystems.com/files/WK3_Datasheet_v1.3.pdf
The caller must ensure exclusive process ownership of the serial port.
"""

import string
import threading


class WinKeyerError(Exception):
    """Device, protocol, or state error; output may be uncertain."""


class WinKeyer:
    """Serial manager. All public operations are serialized within this instance."""

    MAX_MESSAGE = 32
    MAX_OUTSTANDING = 64
    CHARACTERS = frozenset(string.ascii_uppercase + string.digits + " /?.,=+-")

    def __init__(self, port, wpm=20, serial_factory=None):
        self._validate_speed(wpm)
        self.port = port
        self.wpm = wpm
        self._factory = serial_factory
        self._serial = None
        self._lock = threading.RLock()
        self._uncertain = True
        self._error = None
        self._firmware = None
        self._device_status = None
        self._outstanding = 0
        self._busy_seen = False

    @staticmethod
    def _validate_speed(wpm):
        if type(wpm) is not int or not 5 <= wpm <= 99:
            raise ValueError("speed must be an integer from 5 to 99 WPM")

    def _fail(self, error):
        self._error = str(error)
        self._uncertain = True
        port, self._serial = self._serial, None
        if port is not None:
            try:
                port.close()
            except Exception:
                pass
        raise WinKeyerError(self._error) from error

    def _write(self, data):
        if self._serial is None:
            raise WinKeyerError("not connected")
        try:
            if self._serial.write(data) != len(data):
                raise OSError("partial serial write; output is uncertain")
        except Exception as error:
            self._fail(error)

    def connect(self):
        """Open 1200 8N2, require a firmware reply, and set initial speed."""
        with self._lock:
            if self._serial is not None:
                raise WinKeyerError("already connected")
            self._uncertain = True
            self._firmware = self._device_status = None
            try:
                if self._factory is None:
                    import serial
                    factory = serial.Serial
                else:
                    factory = self._factory
                self._serial = factory(port=self.port, baudrate=1200, bytesize=8,
                                       parity="N", stopbits=2, timeout=1,
                                       write_timeout=1)
                self._write(b"\x00\x02")
                response = self._serial.read(1)
                if len(response) != 1 or not 0 < response[0] < 128:
                    raise OSError("missing or invalid firmware response")
                self._firmware = response[0]
                self._write(b"\x0a")
                self._outstanding = 0
                self._busy_seen = False
                self._write(bytes((2, self.wpm)))
                self._error = None
            except WinKeyerError:
                raise
            except Exception as error:
                self._fail(error)

    def close(self):
        """Close host mode and port; closing does not prove output stopped."""
        with self._lock:
            self._uncertain = True
            if self._serial is None:
                return
            self._write(b"\x00\x03")
            port, self._serial = self._serial, None
            try:
                port.close()
            except Exception as error:
                self._fail(error)

    def send(self, text):
        """Submit up to 32 ASCII CW characters; completion remains uncertain."""
        if not isinstance(text, str) or not text or len(text) > self.MAX_MESSAGE:
            raise ValueError("message must contain 1 to 32 characters")
        if not text.isascii() or any(c not in self.CHARACTERS for c in text.upper()):
            raise ValueError("unsupported CW character")
        data = text.upper().encode("ascii")
        with self._lock:
            if self._serial is None:
                raise WinKeyerError("not connected")
            self._read_status()
            if self._device_status is not None and self._device_status & 1:
                raise WinKeyerError("WinKeyer buffer is full; try again shortly")
            if self._outstanding + len(data) > self.MAX_OUTSTANDING:
                raise WinKeyerError("WinKeyer queue limit reached; try again when output is idle")
            self._uncertain = True
            self._write(data)
            self._outstanding += len(data)

    def stop(self):
        """Request immediate buffer clear; it is not an idle confirmation."""
        with self._lock:
            self._uncertain = True
            self._write(b"\x0a")
            self._outstanding = 0
            self._busy_seen = False

    def set_speed(self, wpm):
        self._validate_speed(wpm)
        with self._lock:
            self._write(bytes((2, wpm)))
            self.wpm = wpm

    def _read_status(self):
        if self._serial is not None:
            try:
                count = self._serial.in_waiting
                if count:
                    for byte in self._serial.read(count):
                        if byte & 0xe8 == 0xc0:
                            self._device_status = byte
                            if byte & 4:
                                self._busy_seen = True
                            elif self._busy_seen:
                                self._outstanding = 0
                                self._busy_seen = False
            except Exception as error:
                self._fail(error)

    def status(self):
        """Drain available status bytes and return a snapshot, not completion proof."""
        with self._lock:
            self._read_status()
            return {"connected": self._serial is not None, "uncertain": self._uncertain,
                    "firmware": self._firmware, "device_status": self._device_status,
                    "wpm": self.wpm, "error": self._error}