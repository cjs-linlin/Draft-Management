"""OpenAI-compatible text-to-image and DeepSeek prompt helper (mock/loopback only)."""
import base64
from copy import deepcopy
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
PROJECT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT / 'src/native'))
from PySide6 import QtCore, QtTest

import test_ai_integration as ui_fixtures
from test_ai_integration import APP, settle
import test_volcengine_images as netfix
import volcengine_images as api
import openai_text as ds
from app_settings import AppSettings, SettingsError
from image_platforms import (ALL_PROVIDER_CHOICES, PROVIDER_CHOICES, PROVIDER_DEFAULTS,
                             TEXT_PROVIDER_DEFAULTS, TEXT_IMAGE_SIZES, reference_limits)
from storage import Storage, StorageError, ValidationError

KEY = 'synthetic-text-image-key'


def _messages(content='', status=200):
    return netfix.json_response({'choices': [{'message': {'content': content}}]}, status)


class FakePromptOperation(QtCore.QObject):
    succeeded = QtCore.Signal(object)
    failed = QtCore.Signal(str)
    finished = QtCore.Signal()

    def __init__(self):
        super().__init__()
        self.cancelled = False

    def cancel(self):
        self.cancelled = True
        self.finished.emit()


class FakePromptClient(QtCore.QObject):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.requests = []
        self.probes = []
        self.operations = []

    def complete(self, **parameters):
        self.requests.append(deepcopy(parameters))
        operation = FakePromptOperation()
        self.operations.append(operation)
        return operation

    def probe(self, **parameters):
        self.probes.append(deepcopy(parameters))
        operation = FakePromptOperation()
        self.operations.append(operation)
        return operation

    def shutdown(self):
        for operation in self.operations:
            operation.cancel()


class TextPayloadTests(unittest.TestCase):
    def test_provider_choices_and_defaults(self):
        self.assertEqual([key for key, _ in PROVIDER_CHOICES],
                         ['volcengine', 'minimax', 'siliconflow'])
        self.assertIn(('openai_compat', '自定义 OpenAI 兼容'), ALL_PROVIDER_CHOICES)
        self.assertNotIn('openai_compat', PROVIDER_DEFAULTS)
        profile = TEXT_PROVIDER_DEFAULTS['openai_compat']
        self.assertTrue(profile['api_endpoint'].startswith('https://'))
        self.assertTrue(profile['api_endpoint'].rstrip('/').endswith('/v1'))
        self.assertEqual(profile['generation_model'], 'gpt-image-2')
        self.assertEqual(profile['refinement_model'], '')
        limits = reference_limits('openai_compat', 'gpt-image-2')
        self.assertEqual(limits, {'max_images': 14, 'original_ratio_only': False})

    def test_text_payload_shape_sizes_and_validation(self):
        for ratio, size in TEXT_IMAGE_SIZES.items():
            body = api._prepare_text_payload(('gpt-image-2', '一只戴帽子的猫', (), ratio), threading.Event())
            payload = json.loads(bytes(body))
            self.assertEqual(payload, {'model': 'gpt-image-2', 'prompt': '一只戴帽子的猫',
                                       'n': 1, 'size': size})
            self.assertNotIn('image', payload)
            self.assertNotIn('images', payload)
            self.assertNotIn('response_format', payload)
        self.assertEqual(TEXT_IMAGE_SIZES, {
            'original': '2048x2048', '1:1': '2048x2048', '4:3': '2048x1536',
            '16:9': '2560x1440', '3:4': '1536x2048', '9:16': '1440x2560'})
        invalid = [('', '提示', (), '1:1'), ('x y', '提示', (), '1:1'), ('m', '', (), '1:1'),
                   ('m', '提示', (b'image',), '1:1'), ('m', '提示', (), '2:1')]
        for model, prompt, images, ratio in invalid:
            with self.subTest(model=model, prompt=prompt, ratio=ratio):
                with self.assertRaises(api._SafeError):
                    api._prepare_text_payload((model, prompt, images, ratio), threading.Event())

    def test_endpoint_normalization_and_text_prompt(self):
        self.assertEqual(api.openai_images_endpoint('https://relay.invalid'), 'https://relay.invalid/v1/images/generations')
        self.assertEqual(api.openai_images_endpoint('https://relay.invalid/'), 'https://relay.invalid/v1/images/generations')
        self.assertEqual(api.openai_images_endpoint('https://relay.invalid/v1'), 'https://relay.invalid/v1/images/generations')
        self.assertEqual(api.openai_images_endpoint('https://relay.invalid/v1/'), 'https://relay.invalid/v1/images/generations')
        self.assertEqual(api.openai_images_endpoint('https://relay.invalid/v1/images/generations'),
                         'https://relay.invalid/v1/images/generations')
        self.assertEqual(api.openai_images_endpoint('https://relay.invalid/images/generations'),
                         'https://relay.invalid/images/generations')
        self.assertEqual(api.openai_edits_endpoint('https://relay.invalid'), 'https://relay.invalid/v1/images/edits')
        self.assertEqual(api.openai_edits_endpoint('https://relay.invalid/v1/images/generations'),
                         'https://relay.invalid/v1/images/edits')
        self.assertEqual(api.openai_edits_endpoint('https://relay.invalid/v1/images/edits'),
                         'https://relay.invalid/v1/images/edits')
        self.assertEqual(api.openai_edits_endpoint('https://relay.invalid/images/generations'),
                         'https://relay.invalid/images/edits')
        prompt = api.build_prompt('text2img', '一只猫', '极简风格')
        self.assertIn('一只猫', prompt)
        self.assertIn('极简风格', prompt)
        self.assertNotIn('第一张图片', prompt)
        with self.assertRaises(ValueError):
            api.build_prompt('unknown', 'a', 'b')

    def test_parse_openai_compatible_responses(self):
        raw = json.dumps({'data': [{'b64_json': base64.b64encode(netfix.PNG).decode()}]}).encode()
        result = api._parse_response(raw, False, threading.Event(), 'openai_compat')
        self.assertEqual(result.data, netfix.PNG)
        raw = json.dumps({'data': [{'url': 'https://relay.invalid/x.png'}]}).encode()
        self.assertEqual(api._parse_response(raw, False, threading.Event(), 'openai_compat'),
                         'https://relay.invalid/x.png')
        raw = json.dumps({'error': {'message': 'model not found', 'code': 'bad'}}).encode()
        with self.assertRaises(api._SafeError) as caught:
            api._parse_response(raw, False, threading.Event(), 'openai_compat')
        self.assertIn('model not found', str(caught.exception))

    def test_edits_multipart_payload_shape_sizes_and_validation(self):
        body, boundary = api._prepare_provider_payload(
            'openai_compat', ('relay-model', '让画面更明亮', (netfix.PNG,), 'original'), threading.Event())
        raw = bytes(body)
        self.assertIn(f'--{boundary}\r\nContent-Disposition: form-data; name="model"\r\n\r\nrelay-model\r\n'.encode(), raw)
        self.assertIn(f'--{boundary}\r\nContent-Disposition: form-data; name="prompt"\r\n\r\n让画面更明亮\r\n'.encode(), raw)
        self.assertIn(b'name="n"\r\n\r\n1\r\n', raw)
        self.assertIn(b'name="size"\r\n\r\n2048x1536\r\n', raw)
        self.assertIn(b'name="image"; filename="image1.png"\r\nContent-Type: image/png\r\n\r\n' + netfix.PNG, raw)
        self.assertNotIn(b'name="image[]"', raw)
        self.assertTrue(raw.endswith(f'--{boundary}--\r\n'.encode()))
        # Explicit ratios keep the documented 2K OpenAI size mapping; original picks the closest shape.
        for ratio, expected in [('1:1', '2048x2048'), ('16:9', '2560x1440'), ('9:16', '1440x2560')]:
            body, _ = api._prepare_openai_edit_payload(
                ('relay-model', '提示', (netfix.PNG,), ratio), threading.Event())
            self.assertIn(f'name="size"\r\n\r\n{expected}\r\n'.encode(), bytes(body))
        portrait = netfix.png(24, 40)
        body, _ = api._prepare_openai_edit_payload(
            ('relay-model', '提示', (portrait,), 'original'), threading.Event())
        self.assertIn(b'name="size"\r\n\r\n1536x2048\r\n', bytes(body))
        square = netfix.png(32, 32)
        body, _ = api._prepare_openai_edit_payload(
            ('relay-model', '提示', (square,), 'original'), threading.Event())
        self.assertIn(b'name="size"\r\n\r\n2048x2048\r\n', bytes(body))
        body, boundary = api._prepare_openai_edit_payload(
            ('relay-model', '提示', (netfix.PNG, netfix.PNG), '1:1'), threading.Event())
        raw = bytes(body)
        self.assertEqual(raw.count(b'name="image[]"'), 2)
        self.assertIn(b'filename="image2.png"', raw)
        invalid = [('', '提示', (netfix.PNG,), '1:1'), ('m', '', (netfix.PNG,), '1:1'),
                   ('m', '提示', (), '1:1'), ('m', '提示', (netfix.PNG,), '2:1'),
                   ('m', '提示', (b'not an image',), '1:1')]
        for model, prompt, images, ratio in invalid:
            with self.subTest(model=model, prompt=prompt, ratio=ratio):
                with self.assertRaises(api._SafeError):
                    api._prepare_openai_edit_payload((model, prompt, images, ratio), threading.Event())
        bmp = netfix.png(32, 24, fmt='BMP')
        with self.assertRaises(api._SafeError):
            api._prepare_openai_edit_payload(('m', '提示', (bmp,), '1:1'), threading.Event())


class DeepSeekMessageTests(unittest.TestCase):
    def test_messages_follow_selected_style_and_mode(self):
        messages = ds.build_messages('流程图风格：模块清晰', '第一段\n第二段', expand_existing=False)
        self.assertEqual([item['role'] for item in messages], ['system', 'user'])
        self.assertIn('流程图风格：模块清晰', messages[0]['content'])
        self.assertIn('第一段\n第二段', messages[1]['content'])
        self.assertIn('草稿文字', messages[1]['content'])
        expanded = ds.build_messages('极简风格', '一只猫', expand_existing=True)
        self.assertIn('极简风格', expanded[0]['content'])
        self.assertIn('一只猫', expanded[1]['content'])
        self.assertIn('扩写', expanded[1]['content'])
        fallback = ds.build_messages('', '内容', expand_existing=True)
        self.assertIn('画面描述', fallback[0]['content'])
        with self.assertRaises(ValueError):
            ds.build_messages('', '   ', expand_existing=False)

    def test_endpoint_normalization_and_parse(self):
        self.assertEqual(ds.chat_endpoint('https://api.deepseek.com'), 'https://api.deepseek.com/v1/chat/completions')
        self.assertEqual(ds.chat_endpoint('https://api.deepseek.com/v1/'), 'https://api.deepseek.com/v1/chat/completions')
        self.assertEqual(ds.chat_endpoint('http://10.0.0.5:8080'), 'http://10.0.0.5:8080/v1/chat/completions')
        self.assertEqual(ds.chat_endpoint('https://api.deepseek.com/chat/completions'),
                         'https://api.deepseek.com/chat/completions')
        self.assertEqual(ds.chat_endpoint('http://intranet:9000/chat/completions'), 'http://intranet:9000/chat/completions')
        self.assertEqual(ds.models_endpoint('https://api.deepseek.com'), 'https://api.deepseek.com/v1/models')
        self.assertEqual(ds.models_endpoint('http://intranet:9000/chat/completions'), 'http://intranet:9000/models')
        self.assertEqual(ds.models_endpoint('https://api.deepseek.com/v1/chat/completions'),
                         'https://api.deepseek.com/v1/models')
        self.assertEqual(ds.parse_response(json.dumps({'choices': [{'message': {'content': ' 提示词 '}}]}).encode()),
                         '提示词')
        with self.assertRaises(ds._SafeError):
            ds.parse_response(b'not json')
        with self.assertRaises(ds._SafeError):
            ds.parse_response(json.dumps({'choices': []}).encode())
        with self.assertRaises(ds._SafeError):
            ds.parse_response(json.dumps({'error': {'message': 'quota'}}).encode())

    def test_deepseek_settings_defaults_dpapi_and_migration(self):
        with tempfile.TemporaryDirectory(prefix='deepseek-settings-', dir=Path(__file__).parent) as root:
            store = AppSettings(Path(root))
            snapshot = store.snapshot()
            self.assertEqual(snapshot['version'], 4)
            self.assertEqual(snapshot['text_ai'], {'api_endpoint': 'https://api.deepseek.com',
                                                   'model': 'deepseek-chat'})
            self.assertIn('openai_compat', snapshot['profiles'])
            self.assertFalse(store.has_api_key('text_ai'))
            store.update({'text_ai': {'api_endpoint': 'https://api.deepseek.com/v1', 'model': 'deepseek-chat'}},
                         api_keys={'text_ai': 'synthetic-text-ai-key', 'openai_compat': 'synthetic-compat-key'})
            disk = store.path.read_bytes()
            self.assertNotIn(b'synthetic-text-ai-key', disk)
            reloaded = AppSettings(Path(root))
            self.assertEqual(reloaded.get_api_key('text_ai'), 'synthetic-text-ai-key')
            self.assertEqual(reloaded.get_api_key('openai_compat'), 'synthetic-compat-key')
            self.assertEqual(reloaded.snapshot()['text_ai']['api_endpoint'], 'https://api.deepseek.com/v1')
            before = store.path.read_bytes()
            for invalid in ({'api_endpoint': 'ftp://x.invalid/v1', 'model': 'deepseek-chat'},
                            {'api_endpoint': 'http://user:pass@intranet:8080/v1', 'model': 'm'},
                            {'api_endpoint': 'https://api.deepseek.com', 'model': ' '},
                            {'api_endpoint': 'https://api.deepseek.com'},
                            {'api_endpoint': 'https://api.deepseek.com', 'model': 'm', 'extra': 1}):
                with self.assertRaises(SettingsError):
                    store.update({'text_ai': invalid})
                self.assertEqual(store.path.read_bytes(), before)
            # http:// intranet endpoints with custom ports are accepted.
            store.update({'text_ai': {'api_endpoint': 'http://10.0.0.5:8080/v1', 'model': 'internal-model'}})
            self.assertEqual(AppSettings(Path(root)).snapshot()['text_ai']['api_endpoint'], 'http://10.0.0.5:8080/v1')
            before = store.path.read_bytes()
            # v3 file migrates on load without writing and adds defaults.
            legacy = json.loads(before)
            legacy['version'] = 3
            legacy.pop('text_ai')
            legacy['protected_api_keys'].pop('text_ai')
            # A true pre-update v3 file has no openai_compat profile or credential slot.
            legacy['profiles'].pop('openai_compat')
            legacy['protected_api_keys'].pop('openai_compat')
            store.path.write_text(json.dumps(legacy), encoding='utf-8')
            migrated = AppSettings(Path(root))
            self.assertFalse(migrated.load_error)
            self.assertEqual(migrated.snapshot()['version'], 4)
            self.assertEqual(migrated.snapshot()['text_ai']['model'], 'deepseek-chat')
            self.assertEqual(migrated.snapshot()['profiles']['openai_compat'], TEXT_PROVIDER_DEFAULTS['openai_compat'])
            self.assertEqual(migrated.get_api_key('text_ai'), '')
            self.assertEqual(migrated.get_api_key('openai_compat'), '')
            self.assertEqual(migrated.get_api_key('volcengine'), store.get_api_key('volcengine'))


class LoopbackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), netfix.Handler)
        cls.server.daemon_threads = True
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.origin = f'http://127.0.0.1:{cls.server.server_port}'

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)
        api._POOL.waitForDone(3000)

    def setUp(self):
        self.server.records = []
        self.server.response = lambda *_: netfix.image_response(netfix.PNG)

    wait = netfix.NetworkTests.wait
    track = netfix.NetworkTests.track

    def test_openai_compatible_generate_and_probe(self):
        client = api.ImageClient(allow_loopback_http=True)
        self.addCleanup(client.shutdown)
        operation = client.generate(endpoint=self.origin + '/v1', api_key=KEY, model='gpt-image-2',
                                    prompt='一只猫', images=[], ratio='16:9', provider='openai_compat')
        results, errors, _ = self.wait(operation)
        self.assertFalse(errors)
        self.assertEqual(results[0].data, netfix.PNG)
        method, path, headers, body = self.server.records[0]
        self.assertEqual((method, path), ('POST', '/v1/images/generations'))
        self.assertEqual(headers['Authorization'], 'Bearer ' + KEY)
        payload = json.loads(body)
        self.assertEqual(payload, {'model': 'gpt-image-2', 'prompt': '一只猫', 'n': 1, 'size': '2560x1440'})
        self.server.records = []
        self.server.response = lambda *_: netfix.json_response({'data': [{'id': 'gpt-image-2'}]})
        operation = client.probe(endpoint=self.origin + '/v1', api_key=KEY, provider='openai_compat')
        results, errors, _ = self.wait(operation)
        self.assertFalse(errors)
        self.assertTrue(results[0]['authenticated'])
        self.assertEqual((self.server.records[0][0], self.server.records[0][1]), ('GET', '/v1/models'))

    def test_openai_compatible_edit_uploads_multipart_and_handles_errors(self):
        client = api.ImageClient(allow_loopback_http=True)
        self.addCleanup(client.shutdown)
        operation = client.generate(endpoint=self.origin + '/v1', api_key=KEY, model='tt-image-2.6',
                                    prompt='把无人机美化得更明亮', images=[netfix.PNG, netfix.PNG],
                                    ratio='16:9', provider='openai_compat')
        results, errors, _ = self.wait(operation)
        self.assertFalse(errors)
        self.assertEqual(results[0].data, netfix.PNG)
        method, path, headers, body = self.server.records[0]
        self.assertEqual((method, path), ('POST', '/v1/images/edits'))
        self.assertEqual(headers['Authorization'], 'Bearer ' + KEY)
        content_type = headers['Content-Type']
        self.assertTrue(content_type.startswith('multipart/form-data; boundary='))
        boundary = content_type.split('boundary=', 1)[1]
        self.assertIn(f'--{boundary}\r\n'.encode(), body)
        self.assertIn(b'name="model"\r\n\r\ntt-image-2.6\r\n', body)
        self.assertIn('name="prompt"\r\n\r\n把无人机美化得更明亮\r\n'.encode(), body)
        self.assertIn(b'name="size"\r\n\r\n2560x1440\r\n', body)
        self.assertEqual(body.count(b'name="image[]"'), 2)
        self.assertEqual(body.count(netfix.PNG), 2)
        # Invalid image bytes fail locally without touching the network.
        self.server.records = []
        operation = client.generate(endpoint=self.origin + '/v1', api_key=KEY, model='tt-image-2.6',
                                    prompt='提示', images=[b'not an image'], ratio='1:1', provider='openai_compat')
        _, errors, _ = self.wait(operation)
        self.assertTrue(errors)
        self.assertEqual(self.server.records, [])
        # Reflected credentials are redacted from provider errors.
        self.server.response = lambda *_: netfix.json_response({'error': {'message': KEY}}, status=401)
        operation = client.generate(endpoint=self.origin + '/v1', api_key=KEY, model='tt-image-2.6',
                                    prompt='提示', images=[netfix.PNG], ratio='1:1', provider='openai_compat')
        _, errors, _ = self.wait(operation)
        self.assertIn('API密钥无效', errors[0])
        self.assertNotIn(KEY, errors[0])

    def test_openai_compatible_probe_tolerates_missing_models_route(self):
        client = api.ImageClient(allow_loopback_http=True)
        self.addCleanup(client.shutdown)
        for status in (404, 405):
            with self.subTest(status=status):
                self.server.records = []
                self.server.response = lambda *_, status=status: netfix.json_response(
                    {'error': {'message': 'not supported'}}, status)
                result, errors, _ = self.wait(client.probe(endpoint=self.origin + '/v1',
                                                           api_key=KEY, provider='openai_compat'))
                self.assertFalse(errors)
                self.assertFalse(result[0]['authenticated'])
                self.assertIn('未提供模型列表', result[0]['note'])
                self.assertEqual((self.server.records[0][0], self.server.records[0][1]), ('GET', '/v1/models'))
        # 401/403 still report an authentication failure, never a false pass.
        for status in (401, 403):
            with self.subTest(status=status):
                self.server.response = lambda *_, status=status: netfix.json_response(
                    {'error': {'message': KEY}}, status=status)
                result, errors, _ = self.wait(client.probe(endpoint=self.origin + '/v1',
                                                           api_key=KEY, provider='openai_compat'))
                self.assertFalse(result)
                self.assertTrue(errors)
                self.assertNotIn(KEY, errors[0])

    def test_slow_generation_uses_total_timeout_not_idle_timeout(self):
        client = api.ImageClient(allow_loopback_http=True)
        self.addCleanup(client.shutdown)
        body = json.dumps({'data': [{'b64_json': base64.b64encode(netfix.PNG).decode()}]}).encode()
        self.server.response = lambda *_: (200, {'Content-Type': 'application/json'}, body, 0.2)
        with patch.object(api, 'IDLE_TIMEOUT_MS', 50):
            operation = client.generate(endpoint=self.origin + '/v1', api_key=KEY, model='tt-image-2.6',
                                        prompt='慢速生成', images=[netfix.PNG], ratio='16:9',
                                        provider='openai_compat')
            results, errors, _ = self.wait(operation)
        self.assertFalse(errors)
        self.assertEqual(results[0].data, netfix.PNG)

    def test_deepseek_complete_probe_and_failure(self):
        client = ds.TextClient(allow_loopback_http=True)
        self.addCleanup(client.shutdown)
        messages = ds.build_messages('风格模板', '一只猫', expand_existing=True)
        self.server.response = lambda *_: _messages(' 完整提示词 ')
        operation = client.complete(endpoint=self.origin, api_key=KEY, model='deepseek-chat', messages=messages)
        results, errors, _ = self.wait(operation)
        self.assertFalse(errors)
        self.assertEqual(results[0], '完整提示词')
        method, path, headers, body = self.server.records[0]
        self.assertEqual((method, path), ('POST', '/v1/chat/completions'))
        self.assertEqual(headers['Authorization'], 'Bearer ' + KEY)
        payload = json.loads(body)
        self.assertEqual(payload['model'], 'deepseek-chat')
        self.assertEqual(payload['messages'], messages)
        self.assertFalse(payload['stream'])
        self.server.records = []
        self.server.response = lambda *_: netfix.json_response({'data': [{'id': 'deepseek-chat'}]})
        operation = client.probe(endpoint=self.origin, api_key=KEY)
        results, errors, _ = self.wait(operation)
        self.assertFalse(errors)
        self.assertTrue(results[0]['authenticated'])
        self.assertEqual((self.server.records[0][0], self.server.records[0][1]), ('GET', '/v1/models'))
        self.server.response = lambda *_: netfix.json_response({'error': {'message': KEY}}, status=401)
        operation = client.complete(endpoint=self.origin, api_key=KEY, model='deepseek-chat', messages=messages)
        _, errors, _ = self.wait(operation)
        self.assertIn('API密钥无效', errors[0])
        self.assertNotIn(KEY, errors[0])

    def test_text_ai_intranet_http_empty_key_and_endpoint_suffix(self):
        client = ds.TextClient()
        self.addCleanup(client.shutdown)
        messages = ds.build_messages('风格模板', '一只猫', expand_existing=True)
        self.server.records = []
        self.server.response = lambda *_: _messages('内网提示词')
        operation = client.complete(endpoint=self.origin + '/v1/chat/completions', api_key='',
                                    model='internal-model', messages=messages)
        results, errors, _ = self.wait(operation)
        self.assertFalse(errors)
        self.assertEqual(results[0], '内网提示词')
        method, path, headers, body = self.server.records[0]
        self.assertEqual((method, path), ('POST', '/v1/chat/completions'))
        self.assertNotIn('Authorization', headers)
        self.assertEqual(json.loads(body)['model'], 'internal-model')
        self.server.records = []
        self.server.response = lambda *_: netfix.json_response({'data': [{'id': 'internal-model'}]})
        operation = client.probe(endpoint=self.origin + '/v1', api_key='')
        results, errors, _ = self.wait(operation)
        self.assertFalse(errors)
        self.assertEqual((self.server.records[0][0], self.server.records[0][1]), ('GET', '/v1/models'))
        self.assertNotIn('Authorization', self.server.records[0][2])
        self.server.records = []
        _, errors, _ = self.wait(client.complete(endpoint='ftp://invalid/v1', api_key='',
                                                 model='m', messages=messages))
        self.assertIn('HTTP', errors[0])
        self.assertEqual(self.server.records, [])


class CreateGeneratedTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='create-generated-')
        self.root = Path(self.temp.name)
        self.store = Storage(self.root / 'data')
        category = self.store.state['categories'][0]
        self.category_id, self.page_id = category['id'], category['pages'][0]['id']
        self.metadata = {'mime_type': 'image/png', 'extension': 'png', 'width': 32, 'height': 24}

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def test_appends_numbered_cards_and_rejects_invalid_input(self):
        first = self.store.create_generated(self.category_id, self.page_id, netfix.PNG, self.metadata)
        second = self.store.create_generated(self.category_id, self.page_id, netfix.PNG, self.metadata)
        page = self.store.state['categories'][0]['pages'][0]
        self.assertEqual([card['title'] for card in page['media']], ['AI 生图 1', 'AI 生图 2'])
        self.assertEqual([card['name'] for card in page['media']], ['AI-生图-1.png', 'AI-生图-2.png'])
        self.assertEqual(first['media_id'], page['media'][0]['id'])
        self.assertNotEqual(first['media_id'], second['media_id'])
        self.assertEqual(self.store.asset_path(first['media_id']).read_bytes(), netfix.PNG)
        with self.assertRaises(StorageError):
            self.store.create_generated(self.category_id, 'missing-page', netfix.PNG, self.metadata)
        with self.assertRaises(ValidationError):
            self.store.create_generated(self.category_id, self.page_id, b'', self.metadata)
        with self.assertRaises(ValidationError):
            self.store.create_generated(self.category_id, self.page_id, netfix.PNG,
                                        dict(self.metadata, mime_type='text/plain'))


class TextToImageUITests(unittest.TestCase):
    setUp = ui_fixtures.AIIntegration.setUp
    tearDown = ui_fixtures.AIIntegration.tearDown

    def setUp(self):
        ui_fixtures.AIIntegration.setUp(self)
        self.requests = []
        original_generate = self.window._image_client.generate
        def capture(**parameters):
            self.requests.append(deepcopy(parameters))
            return original_generate(**parameters)
        self.window._image_client.generate = capture
        self.prompt_client = FakePromptClient(self.window)
        self.window._text_ai_client = self.prompt_client
        profiles = self.window.settings_store.snapshot()['profiles']
        profiles['openai_compat'].update(api_endpoint='https://relay.invalid/v1', generation_model='gpt-image-2')
        self.window.settings_store.update({'profiles': profiles},
                                          api_keys={'openai_compat': 'synthetic-compat-key',
                                                    'text_ai': 'synthetic-deepseek-key'})

    def open_text_dialog(self):
        self.window.open_ai_text_image()
        settle(lambda: bool(self.window._ai_previews))
        dialog = self.window._ai_previews[-1]
        settle()
        return dialog

    def test_entry_button_opens_text_tab_and_generation_autosaves_to_page(self):
        dialog = self.open_text_dialog()
        self.assertEqual(dialog.mode, 'text2img')
        self.assertTrue(dialog.mode_buttons['text2img'].isChecked())
        self.assertEqual(dialog.provider_selector.currentData(), 'openai_compat')
        [key for key, _ in PROVIDER_CHOICES]  # reference providers stay out of this selector
        self.assertEqual(dialog.provider_selector.count(), 1)
        self.assertTrue(dialog.prompt_ai_button.isVisible())
        self.assertFalse(dialog.refs_canvas.isVisible())
        self.assertEqual(len(dialog.style_buttons), 6)  # style presets remain available
        dialog.prompt.setPlainText('一只在窗边的猫')
        before = len(self.window.current_page()['media'])
        QtTest.QTest.mouseClick(dialog.generate_button, QtCore.Qt.MouseButton.LeftButton)
        settle()
        request = self.requests[-1]
        self.assertEqual(request['provider'], 'openai_compat')
        self.assertEqual(request['endpoint'], 'https://relay.invalid/v1')
        self.assertEqual(request['model'], 'gpt-image-2')
        self.assertEqual(request['images'], [])
        self.assertIn('一只在窗边的猫', request['prompt'])
        self.assertIn(self.window.settings_store.snapshot()['styles'][0]['prompt'], request['prompt'])
        operation = self.window._image_client.operations[-1]
        operation.succeeded.emit(self.generated)
        operation.finished.emit()
        settle(lambda: len(self.window.current_page()['media']) == before + 1 and dialog._candidate_saved)
        card = self.window.current_page()['media'][-1]
        self.assertEqual(card['title'], 'AI 生图 1')
        self.assertEqual(card['kind'], 'image')
        self.assertEqual(self.store.asset_path(card['id']).read_bytes(), self.generated.data)
        self.assertFalse(dialog.overwrite_button.isVisible())
        self.assertFalse(dialog.add_button.isVisible())
        self.assertEqual(self.requests.count(request), 1)

    def test_text_generation_syncs_into_page_assets_folder(self):
        bound = self.root / 'bound'
        bound.mkdir()
        self.store.bind(bound)
        dialog = self.open_text_dialog()
        dialog.prompt.setPlainText('折线图')
        QtTest.QTest.mouseClick(dialog.generate_button, QtCore.Qt.MouseButton.LeftButton)
        settle()
        operation = self.window._image_client.operations[-1]
        operation.succeeded.emit(self.generated)
        operation.finished.emit()
        settle(lambda: dialog._candidate_saved)
        self.store.sync()
        page_dir = bound / '草稿箱文件' / '01-小标题 1' / '第1页'
        assets = sorted((page_dir / '素材').iterdir())
        self.assertEqual(len(assets), 1)
        self.assertEqual(assets[0].name, '01-AI 生图 1.png')
        self.assertEqual(assets[0].read_bytes(), self.generated.data)

    def test_deepseek_prompt_expands_existing_text_with_selected_style(self):
        dialog = self.open_text_dialog()
        style = self.window.settings_store.snapshot()['styles'][2]
        QtTest.QTest.mouseClick(dialog.style_buttons[style['id']], QtCore.Qt.MouseButton.LeftButton)
        dialog.prompt.setPlainText('一只猫')
        self.assertEqual(self.prompt_client.requests, [])
        QtTest.QTest.mouseClick(dialog.prompt_ai_button, QtCore.Qt.MouseButton.LeftButton)
        settle()
        request = self.prompt_client.requests[-1]
        self.assertEqual(request['model'], 'deepseek-chat')
        self.assertEqual(request['endpoint'], 'https://api.deepseek.com')
        self.assertEqual(request['api_key'], 'synthetic-deepseek-key')
        self.assertIn(style['prompt'], request['messages'][0]['content'])
        self.assertIn('一只猫', request['messages'][1]['content'])
        self.assertTrue(dialog._prompt_busy)
        self.assertFalse(dialog.prompt_ai_button.isEnabled())
        operation = self.prompt_client.operations[-1]
        operation.succeeded.emit('扩写后的完整提示词')
        operation.finished.emit()
        settle()
        self.assertEqual(dialog.prompt.toPlainText(), '扩写后的完整提示词')
        self.assertFalse(dialog._prompt_busy)
        self.assertTrue(dialog.prompt_ai_button.isEnabled())
        self.assertIn('确认', dialog.status.text())
        self.assertEqual(self.requests, [], 'DeepSeek must not trigger paid generation')

    def test_deepseek_reads_page_text_file_when_prompt_empty(self):
        bound = self.root / 'bound'
        bound.mkdir()
        self.store.bind(bound)
        page = self.window.current_page()
        page['text'].append({'id': 'text-card-1', 'text': '第一页要点：地铁广播分区', 'created': 1})
        self.assertTrue(self.window.save_now())
        self.store.sync()
        self.assertTrue((bound / '草稿箱文件' / '01-小标题 1' / '第1页' / '文字.txt').is_file())
        dialog = self.open_text_dialog()
        dialog.prompt.setPlainText('')
        QtTest.QTest.mouseClick(dialog.prompt_ai_button, QtCore.Qt.MouseButton.LeftButton)
        settle()
        request = self.prompt_client.requests[-1]
        self.assertIn('地铁广播分区', request['messages'][1]['content'])
        self.assertIn('草稿文字', request['messages'][1]['content'])
        self.assertIn(self.window.settings_store.snapshot()['styles'][0]['prompt'],
                      request['messages'][0]['content'])

    def test_text_ai_without_text_or_config_reports_without_request(self):
        dialog = self.open_text_dialog()
        dialog.prompt.setPlainText('')
        requested = []
        dialog.settings_requested.connect(requested.append)
        QtTest.QTest.mouseClick(dialog.prompt_ai_button, QtCore.Qt.MouseButton.LeftButton)
        settle()
        self.assertEqual(self.prompt_client.requests, [])
        self.assertIn('没有文字', dialog.status.text())
        # API key is optional: an intranet HTTP endpoint without a key is sent as-is.
        self.window.settings_store.update(
            {}, api_keys={'text_ai': ''})
        self.window.settings_store.update(
            {'text_ai': {'api_endpoint': 'http://10.0.0.5:8080/v1', 'model': 'internal-model'}})
        dialog.reload_settings(preserve_session=True)
        dialog.prompt.setPlainText('一只猫')
        QtTest.QTest.mouseClick(dialog.prompt_ai_button, QtCore.Qt.MouseButton.LeftButton)
        settle()
        request = self.prompt_client.requests[-1]
        self.assertEqual(request['endpoint'], 'http://10.0.0.5:8080/v1')
        self.assertEqual(request['model'], 'internal-model')
        self.assertEqual(request['api_key'], '')
        operation = self.prompt_client.operations[-1]
        operation.finished.emit()
        settle()
        # Missing text AI configuration asks to open settings instead of calling.
        dialog._settings['text_ai'] = {'api_endpoint': '', 'model': ''}
        count = len(self.prompt_client.requests)
        QtTest.QTest.mouseClick(dialog.prompt_ai_button, QtCore.Qt.MouseButton.LeftButton)
        settle()
        self.assertEqual(len(self.prompt_client.requests), count)
        self.assertEqual(requested, ['ai'])
        self.assertIn('文本 AI', dialog.status.text())

    def test_deepseek_failure_and_close_cancel_leave_prompt_untouched(self):
        dialog = self.open_text_dialog()
        dialog.prompt.setPlainText('原提示词')
        QtTest.QTest.mouseClick(dialog.prompt_ai_button, QtCore.Qt.MouseButton.LeftButton)
        settle()
        operation = self.prompt_client.operations[-1]
        operation.failed.emit('请求受限，请稍后手动重试。')
        operation.finished.emit()
        settle()
        self.assertEqual(dialog.prompt.toPlainText(), '原提示词')
        self.assertIn('请求受限', dialog.status.text())
        QtTest.QTest.mouseClick(dialog.prompt_ai_button, QtCore.Qt.MouseButton.LeftButton)
        settle()
        operation = self.prompt_client.operations[-1]
        dialog.reject()
        settle()
        self.assertTrue(operation.cancelled)
        operation.succeeded.emit('晚到结果')
        operation.finished.emit()
        settle()
        self.assertFalse(dialog._prompt_busy)

    def test_image_panel_top_tab_switches_between_modes(self):
        self.window.add_blob(self.original, 'fixture.png', 'image/png')
        page = self.window.current_page()
        dialog = self.window.preview_media(page, page['media'][0])
        settle()
        self.assertEqual(dialog.mode, 'beautify')
        self.assertEqual(dialog.provider_selector.count(), 4)
        self.assertEqual([dialog.provider_selector.itemData(i) for i in range(4)],
                         ['volcengine', 'minimax', 'siliconflow', 'openai_compat'])
        self.assertFalse(dialog.prompt_ai_button.isVisible())
        self.assertTrue(dialog.refs_canvas.isVisible())
        QtTest.QTest.mouseClick(dialog.mode_buttons['text2img'], QtCore.Qt.MouseButton.LeftButton)
        settle()
        self.assertEqual(dialog.mode, 'text2img')
        self.assertEqual(dialog.provider_selector.currentData(), 'openai_compat')
        self.assertEqual(dialog.provider_selector.count(), 1)
        self.assertTrue(dialog.prompt_ai_button.isVisible())
        self.assertFalse(dialog.refs_canvas.isVisible())
        self.assertFalse(dialog.compare_button.isVisible())
        self.assertEqual(dialog.model.currentText(), 'gpt-image-2')
        dialog.prompt.setPlainText('用文字画图')
        before = len(self.window.current_page()['media'])
        QtTest.QTest.mouseClick(dialog.generate_button, QtCore.Qt.MouseButton.LeftButton)
        settle()
        request = self.requests[-1]
        self.assertEqual((request['provider'], request['images']), ('openai_compat', []))
        operation = self.window._image_client.operations[-1]
        operation.succeeded.emit(self.generated)
        operation.finished.emit()
        settle(lambda: len(self.window.current_page()['media']) == before + 1 and dialog._candidate_saved)
        self.assertEqual(self.window.current_page()['media'][-1]['title'], 'AI 生图 1')
        self.assertEqual(self.window.current_page()['media'][0]['name'], 'fixture.png')
        QtTest.QTest.mouseClick(dialog.mode_buttons['beautify'], QtCore.Qt.MouseButton.LeftButton)
        settle()
        self.assertEqual(dialog.mode, 'beautify')
        self.assertEqual(dialog.provider_selector.currentData(), 'openai_compat')
        self.assertEqual(dialog.provider_selector.count(), 4)
        self.assertTrue(dialog.refs_canvas.isVisible())
        self.assertFalse(dialog.prompt_ai_button.isVisible())

    def test_configured_custom_provider_visible_in_beautify_and_reference_modes(self):
        profiles = self.window.settings_store.snapshot()['profiles']
        profiles['openai_compat']['generation_model'] = 'tt-image-2.6'
        self.window.settings_store.update({'selected_provider': 'openai_compat', 'profiles': profiles})
        self.window.add_blob(self.original, 'fixture.png', 'image/png')
        page = self.window.current_page()
        dialog = self.window.preview_media(page, page['media'][0])
        settle()
        self.assertEqual(dialog.mode, 'beautify')
        self.assertEqual(dialog.provider_selector.currentData(), 'openai_compat')
        self.assertEqual(dialog.provider_selector.currentText(), 'OpenAI')
        self.assertEqual(dialog.provider_selector.toolTip(), '自定义 OpenAI 兼容')
        self.assertEqual(dialog.model.currentText(), 'tt-image-2.6')
        self.assertIn('openai_compat',
                      [dialog.provider_selector.itemData(i) for i in range(dialog.provider_selector.count())])
        QtTest.QTest.mouseClick(dialog.mode_buttons['reference'], QtCore.Qt.MouseButton.LeftButton)
        settle()
        self.assertEqual(dialog.mode, 'reference')
        self.assertEqual(dialog.provider_selector.currentData(), 'openai_compat')
        self.assertEqual(dialog.provider_selector.findData('openai_compat'), 3)
        self.assertEqual(dialog.model.currentText(), 'tt-image-2.6')
        dialog.prompt.setPlainText('把这些参考图合成一张更明亮的封面')
        QtTest.QTest.mouseClick(dialog.generate_button, QtCore.Qt.MouseButton.LeftButton)
        settle()
        request = self.requests[-1]
        self.assertEqual(request['provider'], 'openai_compat')
        self.assertEqual(request['endpoint'], 'https://relay.invalid/v1')
        self.assertEqual(request['model'], 'tt-image-2.6')
        self.assertEqual(request['images'], [self.original])
        operation = self.window._image_client.operations[-1]
        operation.failed.emit('合成测试结束'); operation.finished.emit(); settle()

    def test_settings_page_configures_compatible_channel_and_deepseek(self):
        settings = self.window.show_settings('ai')
        settle()
        settings.provider_selector.setCurrentIndex(settings.provider_selector.findData('openai_compat'))
        settle()
        self.assertEqual(settings.endpoint.text(), 'https://relay.invalid/v1')
        self.assertEqual(settings.model.text(), 'gpt-image-2')
        settings.endpoint.setText('https://relay2.invalid/v1')
        settings.model.setText('gpt-image-2.6')
        settings.api_key.setText('synthetic-compat-2')
        self.assertEqual(settings.text_ai_endpoint.text(), 'https://api.deepseek.com')
        self.assertEqual(settings.text_ai_model.text(), 'deepseek-chat')
        settings.text_ai_endpoint.setText('https://api.deepseek.com/v1')
        settings.text_ai_model.setText('deepseek-chat')
        settings.text_ai_key.setText('synthetic-deepseek-2')
        settings.text_ai_probe_button.click()
        settle()
        self.assertEqual(self.prompt_client.probes[-1]['endpoint'], 'https://api.deepseek.com/v1')
        self.assertEqual(self.prompt_client.probes[-1]['api_key'], 'synthetic-deepseek-2')
        self.prompt_client.operations[-1].succeeded.emit({'authenticated': True})
        self.prompt_client.operations[-1].finished.emit()
        settle()
        self.assertIn('鉴权通过', settings.text_ai_probe_status.text())
        settings.save()
        settle()
        loaded = AppSettings(self.store.data_dir)
        snapshot = loaded.snapshot()
        self.assertEqual(snapshot['profiles']['openai_compat']['api_endpoint'], 'https://relay2.invalid/v1')
        self.assertEqual(snapshot['profiles']['openai_compat']['generation_model'], 'gpt-image-2.6')
        self.assertEqual(snapshot['text_ai'], {'api_endpoint': 'https://api.deepseek.com/v1',
                                               'model': 'deepseek-chat'})
        self.assertEqual(loaded.get_api_key('openai_compat'), 'synthetic-compat-2')
        self.assertEqual(loaded.get_api_key('text_ai'), 'synthetic-deepseek-2')

    def test_settings_text_ai_accepts_intranet_http_and_empty_key(self):
        settings = self.window.show_settings('ai')
        settle()
        settings.text_ai_endpoint.setText('http://10.0.0.5:8080/v1')
        settings.text_ai_model.setText('internal-model')
        settings.clear_text_ai_key()
        settings.text_ai_probe_button.click()
        settle()
        probe = self.prompt_client.probes[-1]
        self.assertEqual(probe['endpoint'], 'http://10.0.0.5:8080/v1')
        self.assertEqual(probe['api_key'], '')
        self.prompt_client.operations[-1].succeeded.emit({'authenticated': True})
        self.prompt_client.operations[-1].finished.emit()
        settle()
        self.assertIn('鉴权通过', settings.text_ai_probe_status.text())
        settings.save()
        settle()
        loaded = AppSettings(self.store.data_dir)
        self.assertEqual(loaded.snapshot()['text_ai'],
                         {'api_endpoint': 'http://10.0.0.5:8080/v1', 'model': 'internal-model'})
        self.assertFalse(loaded.has_api_key('text_ai'))


class BindProjectDataScriptTests(unittest.TestCase):
    def load_script(self):
        import importlib.util
        path = PROJECT / 'build' / 'bind-project-data.py'
        spec = importlib.util.spec_from_file_location('bind_project_data', path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_copy_verify_and_rebind_keeps_source_untouched(self):
        from unittest.mock import patch
        script = self.load_script()
        with tempfile.TemporaryDirectory(prefix='bind-script-', dir=Path(__file__).parent) as root:
            root = Path(root)
            data_dir, source, target = root / 'data', root / 'old', root / 'new'
            source.mkdir()
            store = Storage(data_dir)
            store.bind(source)
            category = store.state['categories'][0]
            store.create_generated(category['id'], category['pages'][0]['id'], netfix.PNG,
                                   {'mime_type': 'image/png', 'extension': 'png', 'width': 32, 'height': 24})
            store.sync()
            root_id = store.binding['rootId']
            store.close()
            before = script.tree(source)
            self.assertTrue(before)
            with patch.object(sys, 'argv', ['bind-project-data.py', '--data-dir', str(data_dir),
                                            '--target', str(target)]):
                script.main()
            self.assertEqual(script.tree(source), before, 'source backup must stay untouched')
            after = script.tree(target)
            self.assertEqual(set(after), set(before), 'copy must keep the same file list')
            # Manifest revision and absolute-path index legitimately follow the rebind.
            regenerated = {'草稿箱文件/草稿箱目录.json', '草稿箱文件/目录说明.json'}
            for relative in before:
                if relative not in regenerated:
                    self.assertEqual(after[relative], before[relative], relative)
            index = json.loads((target / '草稿箱文件' / '目录说明.json').read_text(encoding='utf-8'))
            self.assertEqual(Path(index['root_path']), (target / '草稿箱文件').resolve())
            rebound = Storage(data_dir)
            try:
                self.assertEqual(rebound.binding, {'path': str(target.resolve()), 'rootId': root_id})
                result = rebound.sync()
                self.assertEqual(set(script.tree(target)), set(before))
                self.assertEqual(result['rootId'], root_id)
            finally:
                rebound.close()
            with patch.object(sys, 'argv', ['bind-project-data.py', '--data-dir', str(data_dir),
                                            '--target', str(target)]):
                script.main()  # already bound: no-op, not an error


if __name__ == '__main__':
    unittest.main()
