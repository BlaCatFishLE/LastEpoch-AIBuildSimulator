import json
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import unittest

from skilltimeline.server import make_server
from test_stage1 import fixture


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = make_server(0)
        cls.thread = Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.url = f'http://127.0.0.1:{cls.server.server_port}'

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def test_ui_and_assets(self):
        for path, content_type in [('/', 'text/html'), ('/app.js', 'text/javascript'), ('/style.css', 'text/css'), ('/ui-model.mjs', 'text/javascript')]:
            with self.subTest(path=path), urlopen(self.url+path) as response:
                self.assertEqual(response.status, 200)
                self.assertIn(content_type, response.headers['Content-Type'])
                self.assertTrue(response.read())

    def test_examples(self):
        with urlopen(self.url+'/api/examples') as response:
            rows = json.load(response)
        self.assertTrue(any(r['id'] == 'phase0/06-fixed-interval.input.json' for r in rows))
        with urlopen(self.url+'/api/example?id=phase0/07-maintain-buff.input.json') as response:
            self.assertEqual(json.load(response)['name'], '07-maintain-buff')

    def test_simulate_and_field_error(self):
        d = fixture('06-fixed-interval')
        request = Request(self.url+'/api/simulate', data=json.dumps(d).encode(), headers={'Content-Type':'application/json'})
        with urlopen(request) as response:
            self.assertEqual(json.load(response)['summary']['observed_damage'], 300)
        d['tracks'][0]['auto']['interval_s'] = 0
        request.data = json.dumps(d).encode()
        with self.assertRaises(HTTPError) as error:
            urlopen(request)
        self.assertEqual(error.exception.code, 400)
        self.assertEqual(json.load(error.exception)['field'], 'tracks[0].auto.interval_s')

    def test_project_sources_not_served(self):
        with self.assertRaises(HTTPError) as error:
            urlopen(self.url+'/skilltimeline/engine.py')
        self.assertEqual(error.exception.code, 404)

    def test_validate_and_configuration_roundtrip(self):
        d = fixture('07-maintain-buff')
        request = Request(self.url+'/api/validate', data=json.dumps(d).encode(), headers={'Content-Type':'application/json'})
        with urlopen(request) as response:
            loaded=json.load(response)
        self.assertEqual(loaded['tracks'], d['tracks'])
        for document in (d, json.loads(json.dumps(loaded))):
            request = Request(self.url+'/api/simulate', data=json.dumps(document).encode(), headers={'Content-Type':'application/json'})
            with urlopen(request) as response:
                self.assertEqual(json.load(response)['summary']['observed_damage'], 600)

    def test_validate_rejects_invalid_configuration(self):
        d = fixture('01-manual-hit')
        d['tracks'][0]['manual_times_s']=[3]
        request = Request(self.url+'/api/validate', data=json.dumps(d).encode(), headers={'Content-Type':'application/json'})
        with self.assertRaises(HTTPError) as error:
            urlopen(request)
        self.assertEqual(error.exception.code, 400)
        self.assertEqual(json.load(error.exception)['field'], 'tracks[0].manual_times_s[0]')

    def test_validate_preserves_explicit_rule_end_beyond_stop(self):
        d = fixture('07-maintain-buff')
        d['tracks'][0]['auto']['end_s'] = 20
        request = Request(self.url+'/api/validate', data=json.dumps(d).encode(), headers={'Content-Type':'application/json'})
        with urlopen(request) as response:
            self.assertEqual(json.load(response), d)


if __name__ == '__main__':
    unittest.main()
