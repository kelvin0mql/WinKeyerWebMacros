---
sessionId: session-261222-070108-qvrh
---

# Requirements

### Overview
Create a mobile-friendly CW companion to YWC, running natively on Xubuntu and accessible over trusted LAN HTTP. It controls only the attached WinKeyer Mini; no CAT, flrig, audio, or YWC integration.

### Features
- Configure exactly eight named macros in a human-editable JSON file; edits in the browser persist across restarts.
- Send macros with substitutions for operator callsign, contact callsign, contact name, and signal report. Provide editable fields and clear errors for missing values or unknown placeholders.
- Compose ad-hoc text and explicitly send it. Provide speed control, connection/status feedback, and a prominent stop/clear button.
- Prevent accidental duplicate or overlapping transmissions; visibly report rejected requests and hardware errors. Never silently claim a message has finished based on an estimate.
- Work on desktop and iPhone/iPad browsers without microphone permissions; use plain HTTP only on a trusted network.

# Technical Design

### Approach
The new repository has no application code. Use a single Python Flask web service with `pyserial`, serving a small HTML/CSS/JavaScript interface and exclusively owning the serial port. Use `../flrigWebRemote/winkeyer.py` and `WinKeyerTest.py` as references for 1200-baud 8N2, host open/close, speed and clear commands, verifying behavior against the applicable WinKeyer Mini protocol rather than copying their timing assumptions or ASCII-dropping behavior. Do not copy flrig, audio, or Socket.IO dependencies.

### Components and contracts
- A JSON configuration stores exactly eight `{name, text}` macros, station settings, and serial port/speed configuration; write updates atomically and report malformed files or write failures without overwriting existing data. Document defaults, schema, and backup/edit workflow.
- Use explicit tokens `{mycall}`, `{call}`, `{name}`, and `{rst}`; expand on the server against current browser-supplied values, reject unknown/missing tokens and unsupported CW characters before sending. Bound message length and safely handle protocol buffer capacity according to verified device documentation.
- Same-origin JSON endpoints load/save macros, read status, send expanded text, set speed, and stop sending. Serialize device access in one process, reject concurrent sends while busy, and make stop clear pending server-side and device-side output. Validate all requests server-side; never send raw control bytes from text.
- Track actual busy/completion using documented device status and flow control where supported; if completion cannot be confirmed, show an explicit uncertain state instead of reporting success. Handle disconnects, reconnect attempts, and partial writes without automatic retransmission.
- Poll status from the browser; display connection, busy, and errors across clients. The interface provides eight send buttons, macro editing, QSO fields, ad-hoc send, speed, and stop.
- Run a single application process with a production-capable lightweight WSGI server; configure port and bind address, document Linux serial permissions and a stable `/dev/serial/by-id/` device path. Document optional systemd startup and trusted-LAN/firewall limits: HTTP is unencrypted and provides no authentication; do not expose publicly. Add same-origin request checks to mitigate cross-site requests.

### File Structure
- `app.py`: HTTP endpoints and application startup.
- `winkeyer.py`: serialized serial lifecycle, safe sending, status, and stop.
- `config.py`: validated JSON configuration, macro expansion, and atomic persistence.
- `templates/index.html`, `static/app.js`, `static/style.css`: responsive interface.
- `requirements.txt`, `README.md`, example configuration: dependencies, native deployment, device setup, and operation.
- `tests/`: automated server, configuration, and fake-serial tests.

### Architecture
```mermaid
graph LR
Browser -->|HTTP| Flask
Flask --> Config[JSON config]
Flask --> Device[WinKeyer serial manager]
Device --> USB[WinKeyer Mini]
```

# Testing

### Validation
- Automated tests cover eight-macro persistence/restart, invalid files and failed writes, substitutions and missing fields, invalid/control characters, concurrent sends, stop, serial disconnects, partial writes, and accurate status using a fake serial device.
- Exercise API and UI workflows including phone-sized layouts and multiple clients; verify native startup instructions and configuration.
- Hardware acceptance on the actual Mini with a safe test setup: confirm initialization, speed, long-message flow control, clear/stop, disconnect/reconnect, and transmission completion indications. Clearly mark hardware checks unverified if the device is unavailable.

# Delivery Steps

###   Step 1: Build configuration and macro expansion
Eight configurable macros and QSO substitutions are available through validated persistent configuration.
- Create the JSON schema, defaults, atomic persistence, and placeholder expansion in `config.py`.
- Cover restart persistence, invalid data, missing fields, and failed writes with automated tests.

###   Step 2: Implement safe WinKeyer control
A single serial manager sends validated CW and supports speed, status, and stop.
- Implement the verified Mini protocol in `winkeyer.py`, referencing the prior project without importing its timing assumptions.
- Serialize operations, handle flow control and failures, and test with a fake serial device.

###   Step 3: Connect the browser and native deployment
A responsive browser interface operates the device and persists macro edits on the Linux host.
- Add Flask endpoints and the mobile-friendly macro, QSO field, ad-hoc send, status, speed, and stop interface.
- Add API and UI workflow tests, dependency declarations, native startup and serial-permissions documentation, and hardware acceptance instructions.