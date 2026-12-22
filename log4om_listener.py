"""Local Log4OM-compatible callsign receiver for YWC."""

import re
import socket
import threading
import uuid
import xml.etree.ElementTree as ET


class CallsignListener:
    def __init__(self, host='127.0.0.1', port=2241):
        self.socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            self.socket.bind((host, port))
        except OSError:
            self.socket.close()
            raise
        self.socket.settimeout(0.2)
        self.lock = threading.Lock()
        self.cursor = str(uuid.uuid4())
        self.call = None
        self.stopped = threading.Event()
        self.thread = threading.Thread(target=self._serve, daemon=True)

    def start(self):
        self.thread.start()

    def close(self):
        self.stopped.set()
        if self.thread.is_alive():
            self.thread.join()
        self.socket.close()

    def latest(self):
        with self.lock:
            return {'cursor': self.cursor, 'call': self.call}

    def _serve(self):
        while not self.stopped.is_set():
            try:
                data, address = self.socket.recvfrom(4097)
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                response = self._handle(data)
                if response:
                    self.socket.sendto(response, address)
            except (ValueError, ET.ParseError, UnicodeDecodeError, OSError):
                continue

    def _handle(self, data):
        if len(data) > 4096 or b'<!' in data:
            return None
        root = ET.fromstring(data.decode('utf-8'))
        if root.tag != 'RemoteControlRequest':
            return None
        ids = root.findall('MessageId')
        messages = root.findall('RemoteControlMessage')
        if len(ids) != 1 or len(messages) != 1:
            return None
        message_id = str(uuid.UUID(ids[0].text or '')).upper()
        command = messages[0].text
        if command == 'SetCallsign':
            calls = root.findall('Callsign')
            if len(calls) != 1:
                return None
            call = (calls[0].text or '').strip().upper()
            if not re.fullmatch(r'[A-Z0-9/]{3,15}', call) or not re.search(r'[A-Z]', call) or not re.search(r'[0-9]', call):
                return None
            with self.lock:
                self.call = call
                self.cursor = str(uuid.uuid4())
        elif command != 'Alive':
            return None
        return (f'<RemoteControlResponse><MessageId>{message_id}</MessageId>'
                '<Done>True</Done></RemoteControlResponse>').encode('utf-8')