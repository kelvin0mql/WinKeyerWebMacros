import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import create_app
from winkeyer import WinKeyerError


class Device:
    wpm = 18

    def __init__(self):
        self.messages = []
        self.uncertain = False

    def send(self, message):
        if self.uncertain:
            raise WinKeyerError('output may be active')
        self.messages.append(message)
        self.uncertain = True

    def status(self):
        return {'uncertain': self.uncertain}

    def stop(self):
        self.uncertain = True

    def confirm_idle(self):
        self.uncertain = False


class AppTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.device = Device()
        self.path = str(Path(self.tmp.name) / 'macros.json')
        self.client = create_app(self.device, self.path).test_client()
        self.origin = {'Origin': 'http://localhost'}

    def test_persistence_send_log_and_busy(self):
        macros = self.client.get('/api/config').json['macros']
        macros[0]['text'] = '<TX>EE<RX><CLRTX><LOG>'
        self.assertEqual(self.client.put('/api/macros', json={'macros': macros}, headers=self.origin).status_code, 200)
        self.assertEqual(create_app(Device(), self.path).test_client().get('/api/config').json['macros'], macros)
        data = {'macro_index': 0, 'fields': {}, 'qso': {'call': 'T3ST', 'band': '20m'}}
        with patch('app.send_record') as send:
            result = self.client.post('/api/send', json=data, headers=self.origin)
            self.assertEqual(result.status_code, 200)
            self.assertTrue(result.json['clear_tx'])
            send.assert_called_once()
            self.assertEqual(self.device.messages, ['EE'])
            self.assertEqual(self.client.post('/api/send', json=data, headers=self.origin).status_code, 409)
            self.assertEqual(send.call_count, 1)

    def test_invalid_log_does_not_send_cw(self):
        data = {'text': '<TX>EE<RX><LOG>', 'fields': {}, 'qso': {}}
        self.assertEqual(self.client.post('/api/send', json=data, headers=self.origin).status_code, 400)
        self.assertEqual(self.device.messages, [])

    def test_cross_origin_is_rejected(self):
        self.assertEqual(self.client.post('/api/stop', json={}, headers={'Origin': 'http://evil.example'}).status_code, 403)
        self.assertEqual(self.client.post('/api/stop', json={}).status_code, 403)


if __name__ == '__main__':
    unittest.main()