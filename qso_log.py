"""Build and send a single QSO to CQRLOG's ADIF remote listener."""

import re
import socket
from datetime import datetime, timezone


def build_record(fields):
    if not isinstance(fields, dict):
        raise ValueError("QSO fields must be an object")
    def value(key, required=False):
        text = fields.get(key, "")
        if not isinstance(text, str) or len(text) > 256 or any(ord(c) < 32 or ord(c) > 126 for c in text):
            raise ValueError(f"Invalid {key}")
        text = text.strip()
        if required and not text:
            raise ValueError(f"{key} is required")
        return text

    def timestamp(key, default):
        text = value(key)
        if not text:
            return default
        try:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError(f"Invalid {key} time") from exc
        if parsed.tzinfo is None:
            raise ValueError(f"{key} time must include a timezone")
        return parsed.astimezone(timezone.utc)

    now = datetime.now(timezone.utc)
    start = timestamp("start", now)
    end = timestamp("end", now)
    if end < start:
        raise ValueError("End time precedes start time")
    call = value("call", True).upper()
    if not re.fullmatch(r"[A-Z0-9/]+", call):
        raise ValueError("Invalid callsign")
    frequency = value("frequency")
    if frequency and not re.fullmatch(r"\d{1,5}(?:\.\d{1,6})?", frequency):
        raise ValueError("Frequency must be in MHz")
    band = value("band")
    if not frequency and not band:
        raise ValueError("Enter a band or frequency")
    if not frequency:
        if band.lower() != "20m":
            raise ValueError("Enter a frequency in MHz; a fallback is only configured for 20m")
        frequency = "14.025"
    values = {
        "CALL": call, "MODE": "CW", "QSO_DATE": start.strftime("%Y%m%d"),
        "TIME_ON": start.strftime("%H%M%S"), "QSO_DATE_OFF": end.strftime("%Y%m%d"),
        "TIME_OFF": end.strftime("%H%M%S"), "NAME": value("name"),
        "RST_SENT": value("rst_sent"), "RST_RCVD": value("rst_received"),
        "FREQ": frequency, "BAND": band, "STX_STRING": value("exchange_sent"),
        "SRX_STRING": value("exchange_received"),
    }
    return ("WinKeyerWebMacros <ADIF_VER:5>3.1.4 <EOH>" +
            "".join(f"<{key}:{len(val)}>{val}" for key, val in values.items() if val) +
            "<EOR>").encode("ascii")


def send_record(fields, host="127.0.0.1", port=2333):
    record = build_record(fields)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sent = sock.sendto(record, (host, port))
    if sent != len(record):
        raise OSError("Incomplete UDP datagram")