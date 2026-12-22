"""Single-process LAN web service for the WinKeyer companion."""

import os
import threading
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from flask import Flask, jsonify, render_template, request

from config import Macro, expand_macro, load_macros, save_macros, load_station, save_station
from qso_log import build_record, send_record
from winkeyer import WinKeyer, WinKeyerError


def create_app(device=None, config_path=None, callsigns=None):
    app = Flask(__name__)
    app.config['MAX_CONTENT_LENGTH'] = 65536
    path = config_path or os.environ.get('WINKEYER_CONFIG', 'macros.json')
    station_path = Path(path).with_suffix('.station.json')
    device = device or WinKeyer(os.environ.get('WINKEYER_PORT', '/dev/serial/by-id/usb-1a86_USB_Serial-if00-port0'), 18)
    operation_lock = threading.Lock()
    config_lock = threading.Lock()

    @app.before_request
    def protect_writes():
        if request.method in ('POST', 'PUT', 'DELETE'):
            origin = request.headers.get('Origin')
            if not origin or urlsplit(origin).scheme != request.scheme or urlsplit(origin).netloc != request.host:
                return jsonify(error='Same-origin request required'), 403
            if not request.is_json:
                return jsonify(error='JSON required'), 415

    @app.errorhandler(ValueError)
    def invalid(error):
        return jsonify(error=str(error)), 400

    @app.errorhandler(WinKeyerError)
    def hardware_error(error):
        return jsonify(error=str(error)), 409

    @app.errorhandler(OSError)
    def io_error(error):
        return jsonify(error=str(error)), 500

    def body():
        data = request.get_json()
        if not isinstance(data, dict):
            raise ValueError('Expected a JSON object')
        return data

    @app.get('/')
    def index():
        return render_template('index.html')

    @app.get('/api/config')
    def get_config():
        with config_lock:
            macros = load_macros(path)
            station = load_station(station_path)
        return jsonify(macros=[asdict(m) for m in macros], **station, speed=device.wpm)

    @app.put('/api/station')
    def update_station():
        values = body()
        if not values or not set(values) <= {'mycall', 'myname'} or any(not isinstance(value, str) for value in values.values()):
            raise ValueError('Invalid station settings')
        with config_lock:
            station = load_station(station_path)
            station.update(values)
            save_station(station_path, station)
        return jsonify(ok=True)

    @app.put('/api/macros')
    def update_macros():
        values = body().get('macros')
        if not isinstance(values, list) or any(not isinstance(m, dict) or set(m) != {'name', 'text'} for m in values):
            raise ValueError('Invalid macros')
        with config_lock:
            save_macros(path, [Macro(m['name'], m['text']) for m in values])
        return jsonify(ok=True)

    @app.get('/api/status')
    def status():
        return jsonify(device.status())

    @app.get('/api/callsign')
    def latest_callsign():
        response = jsonify(callsigns.latest() if callsigns else {'cursor': None, 'call': None})
        response.headers['Cache-Control'] = 'no-store'
        return response

    @app.post('/api/connect')
    def connect():
        body()
        device.connect()
        return jsonify(ok=True)


    @app.post('/api/stop')
    def stop():
        body()
        device.stop()
        return jsonify(ok=True)

    @app.post('/api/speed')
    def speed():
        device.set_speed(body().get('speed'))
        return jsonify(ok=True)

    @app.post('/api/log')
    def log():
        qso = body().copy()
        qso['end'] = datetime.now(timezone.utc).isoformat()
        send_record(qso)
        return jsonify(message='Sent to CQRLOG; saving is not confirmed')

    @app.post('/api/send')
    def send():
        data = body()
        fields = data.get('fields', {})
        if not isinstance(fields, dict):
            raise ValueError('Invalid contact fields')
        index = data.get('macro_index')
        if index is not None:
            if type(index) is not int or not 0 <= index < 8:
                raise ValueError('Invalid macro index')
            with config_lock:
                text = load_macros(path)[index].text
            if data.get('text') != text:
                raise ValueError('Macro changed on the server; reload the page')
        else:
            text = data.get('text')
        events = expand_macro(text, {key.upper(): value for key, value in fields.items() if isinstance(key, str)})
        message = ''.join(e.text for e in events if e.kind == 'text').strip()
        wants_log = any(e.kind == 'LOG' for e in events)
        clear_tx = any(e.kind == 'CLRTX' for e in events)
        start_qso = any(e.kind == 'QSOSTART' for e in events)
        qso = data.get('qso', {})
        if wants_log:
            if not isinstance(qso, dict):
                raise ValueError('QSO fields must be an object')
            qso = qso.copy()
            qso['end'] = datetime.now(timezone.utc).isoformat()
            build_record(qso)
        if not operation_lock.acquire(blocking=False):
            raise WinKeyerError('Another send request is in progress')
        try:
            if message:
                device.send(message)
            if wants_log:
                try:
                    send_record(qso)
                except OSError as error:
                    return jsonify(error=f'CW may have been sent, but logging failed: {error}'), 500
        finally:
            operation_lock.release()
        return jsonify(clear_tx=clear_tx, start_qso=start_qso, logged=wants_log, message='Send accepted.' + (' QSO sent to CQRLOG; saving is not confirmed.' if wants_log else ''))

    return app


if __name__ == '__main__':
    from waitress import serve
    from log4om_listener import CallsignListener
    callsigns = CallsignListener()
    callsigns.start()
    try:
        serve(create_app(callsigns=callsigns), host=os.environ.get('BIND_ADDRESS', '127.0.0.1'), port=int(os.environ.get('PORT', '8080')), threads=4)
    finally:
        callsigns.close()