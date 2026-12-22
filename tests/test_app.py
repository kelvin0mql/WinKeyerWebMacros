import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import create_app


class Device:
    wpm = 18

    def __init__(self):
        self.messages = []

    def send(self, message):
        self.messages.append(message)

    def status(self):
        return {'connected': True}

    def stop(self):
        pass


class AppTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.device = Device()
        self.path = str(Path(self.tmp.name) / 'macros.json')
        self.client = create_app(self.device, self.path).test_client()
        self.origin = {'Origin': 'http://localhost'}

    def test_persistence_and_repeated_send_log(self):
        macros = self.client.get('/api/config').json['macros']
        macros[0]['text'] = '<TX>EE<RX><CLRTX><LOG>'
        self.assertEqual(self.client.put('/api/macros', json={'macros': macros}, headers=self.origin).status_code, 200)
        self.assertEqual(create_app(Device(), self.path).test_client().get('/api/config').json['macros'], macros)
        data = {'macro_index': 0, 'text': macros[0]['text'], 'fields': {}, 'qso': {'call': 'T3ST', 'band': '20m'}}
        with patch('app.send_record') as send:
            result = self.client.post('/api/send', json=data, headers=self.origin)
            self.assertEqual(result.status_code, 200)
            self.assertTrue(result.json['clear_tx'])
            send.assert_called_once()
            self.assertEqual(self.device.messages, ['EE'])
            self.assertEqual(self.client.post('/api/send', json=data, headers=self.origin).status_code, 200)
            self.assertEqual(send.call_count, 2)
            self.assertEqual(self.device.messages, ['EE', 'EE'])

    def test_station_defaults_and_persistence(self):
        with patch.dict('os.environ', {}, clear=True):
            initial = self.client.get('/api/config').json
            self.assertEqual((initial['mycall'], initial['myname']), ('N0MQL', 'Kel'))
            macros = initial['macros']
            for setting in ({'mycall': 'W1AW'}, {'myname': 'Alice'}):
                self.assertEqual(self.client.put('/api/station', json=setting, headers=self.origin).status_code, 200)
            self.assertEqual(self.client.put('/api/macros', json={'macros': macros}, headers=self.origin).status_code, 200)
            restarted = create_app(Device(), self.path).test_client().get('/api/config').json
            self.assertEqual((restarted['mycall'], restarted['myname']), ('W1AW', 'Alice'))
            self.assertEqual(restarted['macros'], macros)
            self.assertEqual(self.client.put('/api/station', json={'mycall': 12}, headers=self.origin).status_code, 400)
            self.assertEqual(self.client.get('/api/config').json['mycall'], 'W1AW')

    def test_invalid_log_does_not_send_cw(self):
        data = {'text': '<TX>EE<RX><LOG>', 'fields': {}, 'qso': {}}
        self.assertEqual(self.client.post('/api/send', json=data, headers=self.origin).status_code, 400)
        self.assertEqual(self.device.messages, [])

    def test_start_tag_and_myname(self):
        data = {'text': '<QSOSTART>DE <MYNAME>', 'fields': {'myname': 'KELVIN'}}
        result = self.client.post('/api/send', json=data, headers=self.origin)
        self.assertEqual(result.status_code, 200)
        self.assertTrue(result.json['start_qso'])
        self.assertEqual(self.device.messages, ['DE KELVIN'])

    def test_log_end_is_now_and_report_is_sent(self):
        from datetime import datetime, timezone
        from qso_log import build_record
        qso = {'call': 'T3ST', 'band': '20m', 'rst_sent': '599',
               'start': '2020-01-01T00:00:00Z', 'end': '2020-01-01T00:00:00Z'}
        for endpoint, data in [('/api/log', qso),
                               ('/api/send', {'text': 'EE<LOG>', 'qso': qso})]:
            with self.subTest(endpoint=endpoint), patch('app.send_record') as send:
                result = self.client.post(endpoint, json=data, headers=self.origin)
                self.assertEqual(result.status_code, 200)
                fields = send.call_args.args[0]
                self.assertGreaterEqual(datetime.fromisoformat(fields['end']).year, datetime.now(timezone.utc).year)
                self.assertIn(b'<RST_SENT:3>599', build_record(fields))

    def test_rst_is_abbreviated_for_cw_but_not_logging(self):
        data = {'text': '<RST><LOG>', 'fields': {'rst': '599'},
                'qso': {'call': 'T3ST', 'band': '20m', 'rst_sent': '599'}}
        with patch('app.send_record') as send:
            result = self.client.post('/api/send', json=data, headers=self.origin)
            self.assertEqual(result.status_code, 200)
            self.assertEqual(self.device.messages, ['5NN'])
            self.assertEqual(send.call_args.args[0]['rst_sent'], '599')

    def test_cross_origin_is_rejected(self):
        self.assertEqual(self.client.post('/api/stop', json={}, headers={'Origin': 'http://evil.example'}).status_code, 403)
        self.assertEqual(self.client.post('/api/stop', json={}).status_code, 403)


if __name__ == '__main__':
    unittest.main()