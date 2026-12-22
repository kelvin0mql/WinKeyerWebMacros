"""Persistent macro definitions and a small, deliberately limited fldigi parser.

API: Macro(name, text); default_macros(); load_macros(path); save_macros(path,
macros); expand_macro(text, values) -> tuple[MacroEvent, ...]. Paths are supplied
by the caller. A missing file loads eight defaults without creating a file.
JSON is an object containing only "macros", an ordered list of eight objects
with string "name" and "text" fields. Names must be nonempty and unique
(case-insensitively). Invalid input raises ValueError; I/O errors propagate.

Expansion recognizes uppercase MYCALL, CALL, NAME and RST fields, using the
corresponding uppercase keys in values (missing or blank values are errors).
It emits text events and TX, RX, CLRTX and LOG action events, preserving source
order; substitution values are never reparsed. Unsupported tag-shaped strings
raise ValueError, rather than accidentally being sent as text. Other text,
including whitespace, is preserved. No hardware or logging actions happen here.
The caller must interpret actions: fldigi clears the TX pane and logs immediately,
whereas RX is a transmit-buffer control. Event order is not a timing guarantee;
in particular, process immediate actions at macro invocation, not after sending
preceding text. This is a supported subset, not a full fldigi interpreter.
See https://www.w1hkj.org/FldigiHelp/macros_sub_page.html and
https://www.w1hkj.org/FldigiHelp/cw_page.html.
"""

from dataclasses import dataclass
from collections.abc import Mapping
import json
import os
from pathlib import Path
import re
import tempfile


@dataclass(frozen=True)
class Macro:
    name: str
    text: str


@dataclass(frozen=True)
class MacroEvent:
    kind: str
    text: str = ""


_TAG = re.compile(r"<([A-Za-z][A-Za-z0-9_:/@-]*)>")
_FIELDS = frozenset(("MYCALL", "MYNAME", "CALL", "NAME", "RST"))
_ACTIONS = frozenset(("TX", "RX", "CLRTX", "LOG", "QSOSTART"))


def _validate_text(text):
    if not isinstance(text, str):
        raise ValueError("macro text must be a string")
    for match in _TAG.finditer(text):
        tag = match.group(1)
        if tag not in _FIELDS and tag not in _ACTIONS:
            raise ValueError(f"unsupported macro tag: <{tag}>")


def expand_macro(text, values):
    """Expand supported fields into text events and expose actions as events."""
    _validate_text(text)
    if not isinstance(values, Mapping):
        raise ValueError("values must be a mapping")
    events = []
    parts = []
    position = 0
    for match in _TAG.finditer(text):
        parts.append(text[position:match.start()])
        tag = match.group(1)
        if tag in _FIELDS:
            value = values.get(tag)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{tag} must be a nonempty string")
            if tag == "RST":
                value = value.replace("9", "N")
            parts.append(value)
        elif tag in _ACTIONS:
            content = "".join(parts)
            if content:
                events.append(MacroEvent("text", content))
            parts = []
            events.append(MacroEvent(tag))
        else:
            raise ValueError(f"unsupported macro tag: <{tag}>")
        position = match.end()
    parts.append(text[position:])
    content = "".join(parts)
    if content:
        events.append(MacroEvent("text", content))
    return tuple(events)


def default_macros():
    """Return eight independent, empty, named macro slots."""
    return [Macro(f"Macro {number}", "") for number in range(1, 9)]


def _validate(macros):
    if not isinstance(macros, (list, tuple)) or len(macros) != 8:
        raise ValueError("exactly eight macros are required")
    names = set()
    for macro in macros:
        if not isinstance(macro, Macro) or not isinstance(macro.name, str) or not macro.name.strip():
            raise ValueError("each macro must have a nonempty name")
        name = macro.name.strip().casefold()
        if name in names:
            raise ValueError("macro names must be unique")
        names.add(name)
        _validate_text(macro.text)


def load_macros(path):
    """Load and validate macros, or return defaults if the file is absent."""
    try:
        with open(path, encoding="utf-8") as file:
            data = json.load(file)
    except FileNotFoundError:
        return default_macros()
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise ValueError("invalid macro JSON") from error
    if not isinstance(data, dict) or set(data) != {"macros"} or not isinstance(data["macros"], list):
        raise ValueError("expected a macros object")
    macros = []
    for item in data["macros"]:
        if not isinstance(item, dict) or set(item) != {"name", "text"}:
            raise ValueError("expected macro name and text")
        macros.append(Macro(item["name"], item["text"]))
    _validate(macros)
    return macros


def save_macros(path, macros):
    """Validate and atomically replace path with UTF-8 JSON; parent must exist."""
    _validate(macros)
    data = {"macros": [{"name": macro.name, "text": macro.text} for macro in macros]}
    _save_json(path, data)


def load_station(path):
    defaults = {"mycall": os.environ.get("MYCALL", "N0MQL"), "myname": "Kel"}
    try:
        with open(path, encoding="utf-8") as file:
            data = json.load(file)
    except FileNotFoundError:
        return defaults
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise ValueError("invalid station JSON") from error
    if not isinstance(data, dict) or set(data) != set(defaults) or any(not isinstance(value, str) for value in data.values()):
        raise ValueError("invalid station settings")
    return data


def save_station(path, station):
    if not isinstance(station, dict) or set(station) != {"mycall", "myname"} or any(not isinstance(value, str) for value in station.values()):
        raise ValueError("invalid station settings")
    _save_json(path, station)


def _save_json(path, data):
    path = Path(path)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=f".{path.name}.", delete=False) as file:
            temporary = file.name
            json.dump(data, file, ensure_ascii=False, indent=2)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
        temporary = None
    finally:
        if temporary is not None:
            os.unlink(temporary)