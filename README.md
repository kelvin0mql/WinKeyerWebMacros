# WinKeyer Web Macros

Native Python web companion for a WinKeyer and CQRLOG. This is an early prototype; the application itself has not yet been tested end-to-end on DarkMini. It has no CAT control.

## Start on DarkMini

Copy the project to the Linux host, then in its directory:

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
BIND_ADDRESS=0.0.0.0 MYCALL=YOURCALL .venv/bin/python app.py
```

Open `http://192.168.1.128:8080/` on the trusted LAN. The default serial path is `/dev/serial/by-id/usb-1a86_USB_Serial-if00-port0`; override it with `WINKEYER_PORT`. The Linux user needs serial-device permissions (typically membership in `dialout`). Only one process may use the WinKeyer. Do not run multiple app workers or another serial application simultaneously. Set `PORT` to change the web port.

HTTP is unencrypted and there is no authentication. Restrict access with a firewall to a trusted LAN; do not expose this service to the Internet. Same-origin checks are not a substitute for network security.

## Operating

Connect the WinKeyer in the UI. Verify independently that no output is queued or being sent, then confirm idle. At present, repeat this confirmation after every send or stop: completion is not inferred from a timer or unverified status bytes. Stop requests a device buffer clear but does not confirm the radio has stopped. If the device disconnects or a write fails, transmission may be partial; never blindly retry. Messages are limited to 32 supported ASCII CW characters; longer messages and unsupported characters are rejected. These conservative limits are temporary until hardware flow control and completion are verified.

Eight named macros are stored atomically in `macros.json` in the working directory. Use `WINKEYER_CONFIG` to choose another path; back up this file before external edits. Invalid JSON is reported, not overwritten. The UI supports the fldigi tags `<MYCALL>`, `<CALL>`, `<NAME>`, `<RST>`, `<TX>`, `<RX>`, `<CLRTX>`, and `<LOG>` only. `<TX>` and `<RX>` are accepted as compatibility markers, not full fldigi transmit-buffer semantics; `<CLRTX>` clears this browser's text window and `<LOG>` immediately sends a QSO. Other fldigi tags are rejected. Configure your own callsign using `MYCALL` or type it in the browser.

Set CQRLOG to Remote mode for ADIF on the same host. A log action sends UDP to `127.0.0.1:2333`; it cannot confirm saving, so check CQRLOG and keep the fields until verified. A blank frequency with band `20m` uses approximate `14.025` MHz, not the actual frequency. Enter frequency explicitly for all other bands. Start/end times are entered in the browser's local time and converted to UTC; blank values default to the current time. Exchange fields are sent as ADIF `STX_STRING` and `SRX_STRING`; contest-specific CQRLOG handling remains unverified.

## Testing

`python -m unittest discover -s tests` uses fake serial devices and does not transmit. Before operational use, test the actual application on DarkMini with a dummy load: connect, send, stop, disconnect/reconnect, confirm the status behavior, and verify CQRLOG records. The earlier direct WinKeyer `EE` and CQRLOG 14.025 MHz tests did not exercise this application.