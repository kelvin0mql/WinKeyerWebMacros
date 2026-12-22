# WinKeyer Web Macros

Native Python web companion for a WinKeyer and CQRLOG. This is an early prototype. It has no CAT control.

## Start on DarkMini

One-time setup on DarkMini, from the project directory (no sudo needed):

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

To start it after that:

```sh
cd ~/WinKeyerWebMacros
./start_this_app.sh
```

Open `http://192.168.1.128:8081/` on the trusted LAN, then connect the WinKeyer in the web interface. Leave the terminal open while using the app; press Ctrl+C there to stop it. It does not start automatically after a reboot. Port `8081` avoids the `8080` port used by YWC. If the port is already in use, check whether the app is already running.

The default serial path is `/dev/serial/by-id/usb-1a86_USB_Serial-if00-port0`; override it with `WINKEYER_PORT`. The Linux user needs serial-device permissions (typically membership in `dialout`). Only one process may use the WinKeyer. Do not run multiple app workers or another serial application simultaneously. Set `PORT` to change the web port.

HTTP is unencrypted and there is no authentication. Restrict access with a firewall to a trusted LAN; do not expose this service to the Internet. Same-origin checks are not a substitute for network security.

## Operating

Connect the WinKeyer in the UI; connecting clears any text left in its buffer. Consecutive sends no longer require idle confirmation. A conservative 64-character outstanding limit and the WinKeyer's buffer-full status prevent overfilling; if the limit is reached, wait for output to finish and try again. Stop requests a device buffer clear but does not confirm the radio has stopped. If the device disconnects or a write fails, transmission may be partial; never blindly retry. Each message is limited to 32 supported ASCII CW characters; longer messages and unsupported characters are rejected.

Eight named macros are stored atomically in `macros.json` in the working directory. Use `WINKEYER_CONFIG` to choose another path; back up this file before external edits. Invalid JSON is reported, not overwritten. My call and My name default to `N0MQL` and `Kel`; edits are saved when you leave each field in `macros.station.json` alongside the macro file. Back up that file too. If no station settings have been saved, the `MYCALL` environment variable can override the default call. Supported tags include `<MYCALL>`, `<MYNAME>`, `<CALL>`, `<NAME>`, `<RST>`, `<TX>`, `<RX>`, `<CLRTX>`, `<LOG>`, and the app-specific `<QSOSTART>`. Put `<QSOSTART>` in any macro to set the QSO start time when it is successfully sent. `<TX>` and `<RX>` are compatibility markers, not full fldigi transmit-buffer semantics; `<CLRTX>` clears this browser's text window and `<LOG>` immediately sends a QSO. Other tags are rejected.

In `<RST>` substitutions, each `9` is sent as `N` (for example, `599` becomes `5NN`); the report itself remains unchanged for logging.

YWC can fill the Call field: enable its Log4OM callsign integration and point it to `127.0.0.1:2241`. Clicking a callsign in CW Read updates open app pages within about a second; it replaces the current Call but does not send CW. The listener accepts local UDP only and startup fails if port 2241 is already occupied. When YWC runs in Docker, its `127.0.0.1` reaches the Linux host only with host networking; otherwise container networking must be configured to reach the host's loopback listener. A callsign received before a page opens is not applied to that new page.

Set CQRLOG to Remote mode for ADIF on the same host. A log action sends UDP to `127.0.0.1:2333`; it cannot confirm saving, so check CQRLOG. After sending, Call and Name are cleared; the other fields remain. The top Report field is logged as RST sent. A blank frequency uses an approximate General-class CW frequency for the selected band, not the actual frequency; enter the actual frequency when known and update or clear it when changing bands. The 60m fallback is the 5.332 MHz CW channel center. These logging defaults are not operating-frequency recommendations. Start is in the browser's local time and converted to UTC; a blank start defaults to the current time. Logging always sets end to the current time. Exchange fields are sent as ADIF `STX_STRING` and `SRX_STRING`; contest-specific CQRLOG handling remains unverified.

## Testing

`python -m unittest discover -s tests` uses fake serial devices and does not transmit. Test changes on DarkMini with a dummy load, including repeated sends, buffer limits, stop, disconnect/reconnect, and CQRLOG records.