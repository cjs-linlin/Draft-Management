"""Provider contracts exercised through real QtNetwork and synthetic loopback IO."""
import base64
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import re
import ssl
import struct
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from urllib.parse import quote, urlsplit
import zlib

import test_volcengine_images as fixtures
import volcengine_images as api
from image_platforms import PROVIDER_DEFAULTS

KEY = fixtures.KEY
PNG = fixtures.png(128, 128)
MODELS = {provider: profile["generation_model"] for provider, profile in PROVIDER_DEFAULTS.items()}


class ProviderNetworkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), fixtures.Handler)
        cls.server.daemon_threads = True
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.origin = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)
        api._POOL.waitForDone(3000)

    def setUp(self):
        self.server.records = []
        self.server.response = lambda *_: fixtures.image_response(PNG)
        self.client = api.ImageClient(allow_loopback_http=True)
        self.addCleanup(self.client.shutdown)

    track = fixtures.NetworkTests.track
    wait = fixtures.NetworkTests.wait

    def endpoint(self, provider):
        return self.origin + urlsplit(PROVIDER_DEFAULTS[provider]["api_endpoint"]).path

    def generate(self, provider="minimax", **changes):
        arguments = dict(provider=provider, endpoint=self.endpoint(provider), api_key=KEY,
                         model=MODELS[provider], prompt="合成参考图测试", images=[PNG], ratio="original")
        arguments.update(changes)
        return self.client.generate(**arguments)

    def inline_response(self, provider, data=PNG):
        collection = "images" if provider == "siliconflow" else "data"
        return fixtures.json_response({collection: [{"b64_json": base64.b64encode(data).decode()}]})

    def url_response(self, provider, url):
        collection = "images" if provider == "siliconflow" else "data"
        return fixtures.json_response({collection: [{"url": url}]})

    def test_official_endpoint_and_default_model_contracts(self):
        expected = {"minimax": ("api.minimax.cn", "/v1/images/edits", "MiniMax-H3-Image"),
                    "siliconflow": ("api.siliconflow.cn", "/v1/images/generations", "Qwen/Qwen-Image-Edit-2509")}
        for provider, (host, path, model) in expected.items():
            profile = PROVIDER_DEFAULTS[provider]
            url = urlsplit(profile["api_endpoint"])
            self.assertEqual((url.scheme, url.hostname, url.path, url.query), ("https", host, path, ""))
            self.assertEqual(profile["generation_model"], model)
        self.assertEqual(api.MAX_MINIMAX_REQUEST_BYTES, 64 * 1024 * 1024)
        self.assertEqual(api.MINIMAX_TIMEOUT_MS, 600_000)

    def test_minimax_h3_variants_send_reference_edit_contract(self):
        for model in ("MiniMax-H3-Image", "MiniMax-H3-Image-Highspeed"):
            self.server.records = []
            results, errors, _ = self.wait(self.generate(model=model, ratio="16:9"))
            self.assertFalse(errors)
            self.assertEqual(results[0].data, PNG)
            self.assertEqual(len(self.server.records), 1)
            method, path, headers, body = self.server.records[0]
            self.assertEqual((method, path), ("POST", "/v1/images/edits"))
            payload = json.loads(body)
            self.assertEqual(set(payload), {"model", "prompt", "images", "size", "n", "response_format"})
            self.assertEqual((payload["model"], payload["n"], payload["response_format"]), (model, 1, "url"))
            self.assertEqual(base64.b64decode(payload["images"][0]["image_url"].split(",")[1]), PNG)
            self.assertEqual(headers["Authorization"], "Bearer " + KEY)
            self.assertNotIn("X-Enable-Watermark", headers)
            width, height = map(int, payload["size"].split("x"))
            self.assertLess(abs(width / height - 16 / 9), .01)
            self.assertLessEqual(width * height, 20_000_000)

    def test_minimax_14_images_freeze_paths_and_keep_primary_first(self):
        images = [fixtures.png(128 + index, 128) for index in range(14)]
        with tempfile.TemporaryDirectory(prefix="provider-input-") as root:
            primary = Path(root) / "primary.png"
            primary.write_bytes(images[0])
            references = [primary, *images[1:]]
            operation = self.generate(images=references)
            references.clear()
            results, errors, _ = self.wait(operation)
        self.assertTrue(results)
        self.assertFalse(errors)
        payload = json.loads(self.server.records[0][3])
        actual = [base64.b64decode(item["image_url"].split(",")[1]) for item in payload["images"]]
        self.assertEqual(actual, images)

    def test_minimax_reference_size_format_and_original_ratio_rejected_before_post(self):
        invalid = [fixtures.PNG, fixtures.png(127, 128), fixtures.png(128, 513),
                   fixtures.png(8193, 2049), fixtures.png(128, 128, "BMP"),
                   fixtures.png(128, 512), fixtures.png(512, 128)]
        for image in invalid:
            results, errors, _ = self.wait(self.generate(images=[image]))
            self.assertFalse(results)
            self.assertTrue(errors)
        self.assertEqual(self.server.records, [])
        # 4:1 is valid input; selecting a supported output ratio makes it valid.
        results, errors, _ = self.wait(self.generate(images=[fixtures.png(512, 128)], ratio="1:1"))
        self.assertTrue(results)
        self.assertFalse(errors)

    def test_minimax_output_dimensions_at_ratio_boundaries_and_presets(self):
        for image, ratio in [(fixtures.png(384, 128), "original"),
                             (fixtures.png(128, 384), "original"),
                             *[(PNG, ratio) for ratio in api._RATIOS]]:
            results, errors, _ = self.wait(self.generate(images=[image], ratio=ratio))
            self.assertTrue(results)
            self.assertFalse(errors)
            size = json.loads(self.server.records[-1][3])["size"]
            width, height = map(int, size.split("x"))
            self.assertTrue(1 / 3 <= width / height <= 3)
            self.assertTrue(655_360 <= width * height <= 20_000_000)

    def test_minimax_limit_counts_final_serialized_utf8_json(self):
        parameters = (MODELS["minimax"], "含有中文和转义\"的提示", (PNG,), "original")
        body = api._prepare_provider_payload("minimax", parameters, threading.Event())
        with patch.object(api, "MAX_MINIMAX_REQUEST_BYTES", body.size()):
            self.assertEqual(api._prepare_provider_payload("minimax", parameters, threading.Event()), body)
        with patch.object(api, "MAX_MINIMAX_REQUEST_BYTES", body.size() - 1):
            results, errors, _ = self.wait(self.generate(prompt=parameters[1]))
        self.assertFalse(results)
        self.assertIn("64MiB", errors[0])
        self.assertEqual(self.server.records, [])

    def test_minimax_actual_64mib_base64_expansion_is_rejected_before_post(self):
        # Each valid decoded PNG is under 30MiB; Base64 of the two exceeds the
        # real 64MiB request limit despite raw input staying below that limit.
        padded = PNG + bytes(24 * 1024 * 1024)
        self.assertEqual(api._inspect_image(padded, threading.Event()).width, 128)
        results, errors, _ = self.wait(self.generate(images=[padded, padded]))
        self.assertFalse(results)
        self.assertIn("64MiB", errors[0])
        self.assertEqual(self.server.records, [])

    def test_siliconflow_2509_three_slots_preserve_all_images_and_watermark_header(self):
        images = [fixtures.png(128 + index, 128) for index in range(3)]
        self.server.response = lambda *_: self.inline_response("siliconflow")
        results, errors, _ = self.wait(self.generate("siliconflow", images=images))
        self.assertTrue(results)
        self.assertFalse(errors)
        method, path, headers, body = self.server.records[0]
        payload = json.loads(body)
        self.assertEqual((method, path), ("POST", "/v1/images/generations"))
        self.assertEqual(set(payload), {"model", "prompt", "image", "image2", "image3"})
        self.assertEqual([base64.b64decode(payload[name].split(",")[1])
                          for name in ("image", "image2", "image3")], images)
        self.assertEqual(headers["X-Enable-Watermark"], "0")

    def test_siliconflow_legacy_edit_only_sends_one_image(self):
        self.server.response = lambda *_: self.inline_response("siliconflow")
        results, errors, _ = self.wait(self.generate("siliconflow", model="Qwen/Qwen-Image-Edit"))
        self.assertTrue(results)
        self.assertFalse(errors)
        self.assertEqual(set(json.loads(self.server.records[0][3])), {"model", "prompt", "image"})

    def test_custom_model_ids_and_all_references_reach_each_platform(self):
        images = [fixtures.png(128 + index, 128) for index in range(5)]
        for provider in MODELS:
            for model in ('user/model-next-v7', 'image-01-live'):
                self.server.records = []
                self.server.response = lambda *_, provider=provider: self.inline_response(provider)
                results, errors, _ = self.wait(self.generate(provider, model=model, images=images))
                self.assertFalse(errors)
                self.assertEqual(results[0].data, PNG)
                self.assertEqual(len(self.server.records), 1)
                payload = json.loads(self.server.records[0][3])
                self.assertEqual(payload['model'], model)
                values = (payload['images'] if provider == 'minimax' else payload['image']
                          if provider == 'volcengine' else [payload['image']] +
                          [payload[f'image{index}'] for index in range(2, 6)])
                actual = [base64.b64decode((value['image_url'] if isinstance(value, dict) else value).split(',')[1])
                          for value in values]
                self.assertEqual(actual, images)

    def test_siliconflow_selected_ratio_is_submitted_for_server_validation(self):
        self.server.response = lambda *_: self.inline_response('siliconflow')
        results, errors, _ = self.wait(self.generate('siliconflow', model='custom-image-v9', ratio='16:9'))
        self.assertFalse(errors)
        self.assertTrue(results)
        payload = json.loads(self.server.records[0][3])
        width, height = map(int, payload['image_size'].split('x'))
        self.assertLess(abs(width / height - 16 / 9), .01)

    def test_invalid_inputs_and_unimplemented_platforms_have_zero_posts(self):
        requests = [("minimax", dict(images=[PNG] * 15)),
                    ("minimax", dict(ratio="99:1")),
                    ("siliconflow", dict(images=[PNG] * 15)),
                    *[(provider, dict(model=model)) for provider in MODELS
                      for model in ('', 'bad\nmodel')],
                    *[(provider, dict(images=[])) for provider in MODELS]]
        for provider, changes in requests:
            results, errors, _ = self.wait(self.generate(provider, **changes))
            self.assertFalse(results)
            self.assertTrue(errors)
        for provider in ("zhipu", "bigmodel", "unknown", None):
            arguments = dict(endpoint=self.endpoint("minimax"), api_key=KEY, provider=provider)
            results, errors, _ = self.wait(self.client.generate(**arguments, model="glm-image",
                                                                prompt="合成测试", images=[PNG]))
            self.assertFalse(results)
            self.assertTrue(errors)
            self.wait(self.client.probe(**arguments))
        self.assertEqual(self.server.records, [])

    def test_platform_errors_display_real_message_and_code_without_retry(self):
        responses = [fixtures.json_response({'error': {'code': 'ModelNotFound', 'message': 'Unknown model custom-v9'}}, 400),
                     fixtures.json_response({'code': 20012, 'message': '当前模型不支持参考图'}, 422),
                     fixtures.json_response({'error': {'message': 'Model unavailable'}}),
                     fixtures.json_response({'data': [{'error': {'code': 'blocked', 'message': 'Image declined'}}]}),
                     fixtures.json_response({'base_resp': {'status_code': 1004, 'status_msg': '平台鉴权失败'}}),
                     fixtures.json_response({'code': 'ModelNotFound', 'message': 'CUSTOM MODEL IS UNAVAILABLE', 'data': []})]
        for response, expected in zip(responses, ('ModelNotFound', '当前模型不支持参考图', 'Model unavailable',
                                                  'Image declined', '平台鉴权失败', 'CUSTOM MODEL IS UNAVAILABLE')):
            self.server.records = []
            self.server.response = lambda *_, response=response: response
            results, errors, _ = self.wait(self.generate(model='user-custom-v9'))
            self.assertFalse(results)
            self.assertIn(expected, errors[0])
            self.assertEqual(len(self.server.records), 1)

    def test_platform_error_reflection_is_redacted_and_plain_text(self):
        for status in (200, 400):
            self.server.response = lambda *_, status=status: fixtures.json_response(
                {'error': {'code': KEY, 'message': '<b>invalid</b>\nBearer ' + KEY}}, status)
            results, errors, _ = self.wait(self.generate(model='custom-v9'))
            self.assertFalse(results)
            self.assertNotIn(KEY, errors[0])
            self.assertNotIn('<', errors[0])
            self.assertNotIn('\n', errors[0])

    def test_encoded_key_variants_and_long_errors_never_leak_credentials(self):
        secret = 'sk-005+secret/KEY=='
        standard = base64.b64encode(secret.encode()).decode()
        urlsafe = base64.urlsafe_b64encode(secret.encode()).decode()
        percent_lower = lambda value: re.sub(r'%[0-9A-F]{2}', lambda match: match[0].lower(), value)
        variants = {secret, quote(secret), percent_lower(quote(secret)), quote(quote(secret)), percent_lower(quote(secret, safe='')),
                    quote(secret, safe='').replace('%2B', '%2b'), standard, standard.rstrip('='),
                    urlsafe, urlsafe.rstrip('='), percent_lower(quote(standard, safe=''))}
        for status in (200, 400):
            for value in variants:
                self.server.response = lambda *_, value=value, status=status: fixtures.json_response(
                    {'error': {'message': 'invalid ' + value + ' ' + 'detail ' * 200}}, status)
                results, errors, _ = self.wait(self.generate(model='custom-v9', api_key=secret))
                self.assertFalse(results)
                self.assertNotIn(secret, errors[0])
                self.assertNotIn(value, errors[0])
                self.assertIn('[已隐藏]', errors[0])
                self.assertLessEqual(len(errors[0]), 500)

    def test_invalid_unicode_credential_finishes_without_post(self):
        results, errors, finished = self.wait(self.generate(api_key='invalid\ud800credential'))
        self.assertFalse(results)
        self.assertEqual(len(errors), 1)
        self.assertEqual(len(finished), 1)
        self.assertEqual(self.server.records, [])

    def test_all_providers_normalize_base64_and_credential_free_url_downloads(self):
        for provider in MODELS:
            for inline in (True, False):
                self.server.records = []
                def response(method, path, body):
                    if method == "POST":
                        return self.inline_response(provider) if inline else self.url_response(provider, self.origin + "/output.png")
                    return 200, {"Content-Type": "image/png"}, PNG, 0
                self.server.response = response
                results, errors, _ = self.wait(self.generate(provider))
                self.assertFalse(errors)
                self.assertEqual(results[0].data, PNG)
                self.assertEqual([record[0] for record in self.server.records], ["POST"] if inline else ["POST", "GET"])
                if not inline:
                    headers = self.server.records[1][2]
                    self.assertNotIn("Authorization", headers)
                    self.assertNotIn("X-Enable-Watermark", headers)

    def test_all_providers_reject_credential_reflection_and_unsafe_download_urls(self):
        text = b"Comment\0" + KEY.encode()
        chunk = struct.pack(">I", len(text)) + b"tEXt" + text + struct.pack(">I", zlib.crc32(b"tEXt" + text))
        reflected = PNG[:33] + chunk + PNG[33:]
        for provider in MODELS:
            for url in (self.origin + "/output?key=" + KEY, "http://example.invalid/output.png"):
                self.server.records = []
                self.server.response = lambda *_, url=url: self.url_response(provider, url)
                results, errors, _ = self.wait(self.generate(provider))
                self.assertFalse(results)
                self.assertTrue(errors)
                self.assertEqual(len(self.server.records), 1)
            for inline in (True, False):
                def response(method, path, body):
                    if method == "POST":
                        return self.inline_response(provider, reflected) if inline else self.url_response(provider, self.origin + "/output.png")
                    return 200, {"Content-Type": "image/png"}, reflected, 0
                self.server.response = response
                results, errors, _ = self.wait(self.generate(provider))
                self.assertFalse(results)
                self.assertEqual(errors, ["服务返回的图片内容无效。"])

    def test_all_provider_errors_redirects_and_malformed_responses_are_safe_without_retry(self):
        for provider in MODELS:
            collection = "images" if provider == "siliconflow" else "data"
            responses = [fixtures.json_response({"message": KEY}, status) for status in (401, 403, 429, 500)]
            responses += [fixtures.json_response({}, 302, {"Location": self.origin + "/leak?key=" + KEY}),
                          (200, {}, b"bad json " + KEY.encode(), 0),
                          fixtures.json_response({collection: [{"b64_json": "invalid" + KEY}]}),
                          fixtures.json_response({collection: [{"error": {"message": KEY}}]}),
                          fixtures.json_response({collection: [{"url": "x"}] * 2})]
            for response in responses:
                self.server.records = []
                self.server.response = lambda *_, response=response: response
                results, errors, _ = self.wait(self.generate(provider))
                self.assertFalse(results)
                self.assertTrue(errors)
                self.assertNotIn(KEY, errors[0])
                self.assertEqual(len(self.server.records), 1)

    def test_probe_all_provider_endpoints_get_only_same_origin_models(self):
        self.server.response = lambda *_: fixtures.json_response({"data": [{"id": "synthetic-model"}]})
        for provider in MODELS:
            endpoints = [self.endpoint(provider)]
            if provider == "minimax":
                endpoints.append(self.origin + "/v1/images/generations")
            for endpoint in endpoints:
                self.server.records = []
                results, errors, _ = self.wait(self.client.probe(provider=provider, endpoint=endpoint, api_key=KEY))
                self.assertFalse(errors)
                self.assertTrue(results[0]["authenticated"])
                expected = "/api/v3/models" if provider == "volcengine" else "/v1/models"
                self.assertEqual([(r[0], r[1]) for r in self.server.records], [("GET", expected)])
                self.assertNotIn("X-Enable-Watermark", self.server.records[0][2])

    def test_probe_http_200_business_failure_is_not_authenticated(self):
        for provider in MODELS:
            for document in ({'code': 401, 'message': 'API key invalid', 'data': []},
                             {'code': 'Unauthorized', 'message': 'API key invalid', 'data': [{'id': 'model'}]}):
                self.server.records = []
                self.server.response = lambda *_, document=document: fixtures.json_response(document)
                results, errors, _ = self.wait(self.client.probe(provider=provider,
                    endpoint=self.endpoint(provider), api_key=KEY))
                self.assertFalse(results)
                self.assertIn('API key invalid', errors[0])
                self.assertEqual([record[0] for record in self.server.records], ['GET'])
            self.server.response = lambda *_: fixtures.json_response({'data': []})
            results, errors, _ = self.wait(self.client.probe(provider=provider,
                endpoint=self.endpoint(provider), api_key=KEY))
            self.assertFalse(errors)
            self.assertEqual(results, [{'authenticated': True, 'models': []}])

    def test_all_provider_download_redirects_stop_without_forwarding_credentials(self):
        for provider in MODELS:
            self.server.records = []
            def response(method, path, body):
                if method == "POST":
                    return self.url_response(provider, self.origin + "/redirect.png")
                return 302, {"Location": self.origin + "/leak"}, b"", 0
            self.server.response = response
            results, errors, _ = self.wait(self.generate(provider))
            self.assertFalse(results)
            self.assertTrue(errors)
            self.assertEqual([record[0] for record in self.server.records], ["POST", "GET"])
            self.assertNotIn("Authorization", self.server.records[1][2])
            self.assertNotIn("X-Enable-Watermark", self.server.records[1][2])

    def test_minimax_600s_applies_only_to_generation_not_probe_or_download(self):
        def response(method, path, body):
            if method == "POST":
                return (*self.url_response("minimax", self.origin + "/output.png")[:3], .1)
            return 200, {"Content-Type": "image/png"}, PNG, .1
        self.server.response = response
        operation = self.generate()
        tracked = self.track(operation)
        deadline = time.monotonic() + 2
        while not self.server.records and time.monotonic() < deadline:
            fixtures.pump(5)
        self.assertTrue(self.server.records)
        self.assertEqual(operation._timer.interval(), 600_000)
        self.assertEqual(operation._reply.request().transferTimeout(), 600_000)
        while len(self.server.records) < 2 and time.monotonic() < deadline:
            fixtures.pump(5)
        self.assertEqual(len(self.server.records), 2)
        self.assertEqual(operation._reply.request().transferTimeout(), api.IDLE_TIMEOUT_MS)
        self.wait(operation, tracked)
        self.server.records = []
        self.server.response = lambda *_: fixtures.json_response({"data": [{"id": "synthetic-model"}]}, delay=.1)
        operation = self.client.probe(provider="minimax", endpoint=self.endpoint("minimax"), api_key=KEY)
        tracked = self.track(operation)
        deadline = time.monotonic() + 2
        while not self.server.records and time.monotonic() < deadline:
            fixtures.pump(5)
        self.assertTrue(self.server.records)
        self.assertEqual(operation._timer.interval(), api.PROBE_TIMEOUT_MS)
        self.assertEqual(operation._reply.request().transferTimeout(), api.IDLE_TIMEOUT_MS)
        self.wait(operation, tracked)

    def test_new_provider_actual_self_signed_tls_certificate_is_rejected(self):
        with tempfile.TemporaryDirectory(prefix="provider-tls-") as root:
            cert, key = Path(root) / "certificate.pem", Path(root) / "private.pem"
            cert.write_text(fixtures.TLS_CERT, encoding="ascii")
            key.write_text(fixtures.TLS_KEY, encoding="ascii")
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(cert, key)
            server = ThreadingHTTPServer(("127.0.0.1", 0), fixtures.Handler)
            server.daemon_threads = True
            server.records = []
            server.response = lambda *_: fixtures.json_response({"data": []})
            server.socket = context.wrap_socket(server.socket, server_side=True)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                for provider in ("minimax", "siliconflow"):
                    path = urlsplit(PROVIDER_DEFAULTS[provider]["api_endpoint"]).path
                    endpoint = f"https://127.0.0.1:{server.server_port}{path}"
                    results, errors, _ = self.wait(self.client.probe(provider=provider, endpoint=endpoint, api_key=KEY))
                    self.assertFalse(results)
                    self.assertIn("TLS", errors[0])
                self.assertEqual(server.records, [])
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=2)

    def test_probe_failure_noncanonical_and_reflected_models_never_generate(self):
        for provider in MODELS:
            for status in (401, 403, 404, 405, 302):
                self.server.records = []
                self.server.response = lambda *_, status=status: fixtures.json_response({"message": KEY}, status)
                self.wait(self.client.probe(provider=provider, endpoint=self.endpoint(provider), api_key=KEY))
                self.assertEqual([record[0] for record in self.server.records], ["GET"])
            self.server.records = []
            for endpoint in (self.endpoint(provider) + "?auth=opaque", self.origin + "/custom"):
                self.wait(self.client.probe(provider=provider, endpoint=endpoint, api_key=KEY))
            self.assertEqual(self.server.records, [])
            self.server.response = lambda *_: fixtures.json_response({"data": [{"id": KEY}]})
            results, errors, _ = self.wait(self.client.probe(provider=provider, endpoint=self.endpoint(provider), api_key=KEY))
            self.assertFalse(results)
            self.assertTrue(errors)

    def test_new_providers_cancel_preparation_and_inflight_post_immediately(self):
        for provider in ("minimax", "siliconflow"):
            self.server.records = []
            started = threading.Event()
            def slow(provider, parameters, event):
                started.set()
                while not event.wait(.005):
                    pass
                raise api._SafeError("已取消。")
            with patch.object(api, "_prepare_provider_payload", slow):
                operation = self.generate(provider)
                tracked = self.track(operation)
                deadline = time.monotonic() + 2
                while not started.is_set() and time.monotonic() < deadline:
                    fixtures.pump(5)
                self.assertTrue(started.is_set())
                start = time.perf_counter()
                operation.cancel()
                self.assertLess(time.perf_counter() - start, .1)
                self.wait(operation, tracked)
            self.assertTrue(api._POOL.waitForDone(1000))
            self.assertEqual(self.server.records, [])
            self.server.response = lambda *_: (*self.inline_response(provider)[:3], .2)
            operation = self.generate(provider)
            tracked = self.track(operation)
            deadline = time.monotonic() + 2
            while not self.server.records and time.monotonic() < deadline:
                fixtures.pump(5)
            self.assertTrue(self.server.records)
            start = time.perf_counter()
            operation.cancel()
            self.assertLess(time.perf_counter() - start, .1)
            self.wait(operation, tracked)
            fixtures.pump(250)
            self.assertEqual((len(tracked[0]), len(tracked[1]), len(tracked[2])), (0, 1, 1))
            self.assertEqual(len(self.server.records), 1)

    def test_new_provider_timeouts_bounded_responses_and_tls_have_no_paid_retry(self):
        for provider in ("minimax", "siliconflow"):
            self.server.records = []
            timeout_name = "MINIMAX_TIMEOUT_MS" if provider == "minimax" else "TOTAL_TIMEOUT_MS"
            self.server.response = lambda *_: (*self.inline_response(provider)[:3], .25)
            with patch.object(api, timeout_name, 60):
                results, errors, _ = self.wait(self.generate(provider))
            self.assertFalse(results)
            self.assertIn("超时", errors[0])
            self.assertLessEqual(len(self.server.records), 1)
            self.server.records = []
            self.server.response = lambda *_: (200, {}, b"x" * 8000, 0)
            with patch.object(api, "MAX_JSON_BYTES", 1024):
                results, errors, _ = self.wait(self.generate(provider))
            self.assertFalse(results)
            self.assertIn("安全限制", errors[0])
            self.server.records = []
            self.wait(self.client.probe(provider=provider, endpoint=self.endpoint(provider).replace("http:", "https:"), api_key=KEY))
            self.assertEqual(self.server.records, [])


if __name__ == "__main__":
    unittest.main()
