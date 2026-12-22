import socket
import unittest
import uuid
import xml.etree.ElementTree as ET

from app import create_app
from log4om_listener import CallsignListener


class CallsignListenerTests(unittest.TestCase):
    def setUp(self):
        self.listener = CallsignListener(port=0)
        self.listener.start()
        self.addCleanup(self.listener.close)
        self.client = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.client.settimeout(0.3)
        self.addCleanup(self.client.close)
        self.address = self.listener.socket.getsockname()

    def send(self, command, payload=''):
        message_id = str(uuid.uuid4()).upper()
        message = (f'<RemoteControlRequest><MessageId>{message_id}</MessageId>'
                   f'<RemoteControlMessage>{command}</RemoteControlMessage>{payload}</RemoteControlRequest>')
        self.client.sendto(message.encode(), self.address)
        return message_id

    def test_ywc_udp_and_browser_api(self):
        app = create_app(callsigns=self.listener).test_client()
        before = app.get('/api/callsign').json
        message_id = self.send('Alive')
        response = ET.fromstring(self.client.recv(4096))
        self.assertEqual((response.findtext('MessageId'), response.findtext('Done')), (message_id, 'True'))
        self.assertEqual(app.get('/api/callsign').json, before)
        message_id = self.send('SetCallsign', '<Callsign>k1abc/p</Callsign>')
        response = ET.fromstring(self.client.recv(4096))
        self.assertEqual((response.findtext('MessageId'), response.findtext('Done')), (message_id, 'True'))
        latest = app.get('/api/callsign')
        self.assertEqual(latest.json['call'], 'K1ABC/P')
        self.assertNotEqual(latest.json['cursor'], before['cursor'])
        self.assertEqual(latest.headers['Cache-Control'], 'no-store')
        self.send('SetCallsign', '<Callsign>k1abc/p</Callsign>')
        self.client.recv(4096)
        self.assertNotEqual(app.get('/api/callsign').json['cursor'], latest.json['cursor'])

    def test_invalid_messages_do_not_change_call(self):
        before = self.listener.latest()
        for data in (b'<broken', b'<!DOCTYPE foo><foo/>', b'x' * 4097):
            self.client.sendto(data, self.address)
        self.send('SetCallsign', '<Callsign>NOT-A-CALL</Callsign>')
        with self.assertRaises(socket.timeout):
            self.client.recv(4096)
        self.assertEqual(self.listener.latest(), before)
        self.send('SetCallsign', '<Callsign>N0MQL</Callsign>')
        self.client.recv(4096)
        self.assertEqual(self.listener.latest()['call'], 'N0MQL')

    def test_port_conflict_is_reported(self):
        with self.assertRaises(OSError):
            CallsignListener(port=self.address[1])