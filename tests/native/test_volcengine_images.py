"""Real QtNetwork against loopback only; synthetic credentials and tiny images."""
import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import ssl
import struct
import subprocess
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
import zlib
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QBuffer, QByteArray, QIODevice
from PySide6.QtGui import QImage
from PySide6.QtNetwork import QNetworkRequest, QSslSocket
from PySide6.QtWidgets import QApplication

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src" / "native"))
import volcengine_images as api
from app_settings import DEFAULT_ENDPOINT, DEFAULT_MODEL

KEY = "synthetic-network-only-key-001"
# Public test fixture generated in memory, never installed into a certificate store.
TLS_CERT = """-----BEGIN CERTIFICATE-----
MIICvjCCAaagAwIBAgIJANAuPgvBErcAMA0GCSqGSIb3DQEBCwUAMBQxEjAQBgNV
BAMTCWxvY2FsaG9zdDAeFw0yNTAxMDEwMDAwMDBaFw0zNjAxMDEwMDAwMDBaMBQx
EjAQBgNVBAMTCWxvY2FsaG9zdDCCASIwDQYJKoZIhvcNAQEBBQADggEPADCCAQoC
ggEBAMGysgYEdETHgIcHax/JmL/2wBDQbNcP4zGEuGaGWnxMrPQ1nGI/CpoGnWmG
mAOvoNBdD1rzojm1cpaReJmtgmsNCPrU727Xvd2N/lybhbq7wZ7iJa4OoJuf61qt
FNVl9JRmHehs1cDKWCMy76gmeJPfd+HbnOwgJgOTscssVGhGvF+qoTo1S0BbL+GN
2faF+5NOzEieiG35jXF7TxqGjVt/wc+GExWcWQrYChVQZ3kplUAXjsLLKLO37BDp
+SGUdNxd+3b4iB5S04UUTmNewIxPimmo0IDS2/W639YnUJc3JuTszg9hdAwdzCkj
pGUczA247PVXS0FP5WzBOKpNuPkCAwEAAaMTMBEwDwYDVR0RBAgwBocEfwAAATAN
BgkqhkiG9w0BAQsFAAOCAQEArMu8ZGDJ7VPiwryoTUTAsiUB2ce9GoMbuJVi2qXb
Rrhhw6SHZ1V2IzuR9NHEoQVzukC0SHbEHO2La7XIS8HupSFgctMJJLS4u89wAyMd
9jHTAOhHgwTE3s1fPQehM2TVHOTZYthLT6qaYRhteevbaQZxxIofVRRP6W6nx8E3
A+mazPdcI6CpR4dtnsD+awE0suag0y9qLmQeagcgxJWFNpQp2NEdYHKZg+52WQki
R+FKcwuhqAemapnN/xe95HzVydgfUu8tLcW3/tcqr57wuFiRSuMj65YaXLgHr97z
+NHLrOVpiDzFtSQz6j3GlU7aq72vFbt1dd8jxWHMFKiUjg==
-----END CERTIFICATE-----"""
TLS_KEY = """-----BEGIN PRIVATE KEY-----
MIIEvgIBADANBgkqhkiG9w0BAQEFAASCBKgwggSkAgEAAoIBAQDBsrIGBHREx4CH
B2sfyZi/9sAQ0GzXD+MxhLhmhlp8TKz0NZxiPwqaBp1phpgDr6DQXQ9a86I5tXKW
kXiZrYJrDQj61O9u173djf5cm4W6u8Ge4iWuDqCbn+tarRTVZfSUZh3obNXAylgj
Mu+oJniT33fh25zsICYDk7HLLFRoRrxfqqE6NUtAWy/hjdn2hfuTTsxInoht+Y1x
e08aho1bf8HPhhMVnFkK2AoVUGd5KZVAF47Cyyizt+wQ6fkhlHTcXft2+IgeUtOF
FE5jXsCMT4ppqNCA0tv1ut/WJ1CXNybk7M4PYXQMHcwpI6RlHMwNuOz1V0tBT+Vs
wTiqTbj5AgMBAAECggEBAKjUe60ZBsrIZXPMeIfdbMGtbl15fdS6aVnJB/19D7OW
FY5KiENuFWyJZX0MLsXPuEjFRFQPVZAdYoJwy4CPpsRuOSyAmy2u6DQLxvCrMhW/
/5TgIt2irETZUAfaIvWaB2Ot2lWzP2DqPYZ4qEGVPrYNKu33QMDjiJ7HhknEGtJD
iLyDDwhQBG7gLdQcJwOPPMSG9NK2Hzmh4Fhrmvmi5jZwKi8d+WyYDn0Z9NXaFskJ
mqqzimZKZPamCOUwwDR7Iqd6XDFGqkojKHkCvHWcwI/X3hsxFRyXhn/LkMpUz6is
3lK8M1IOxfo+KO8/oMH87zTpRsBonW4U5m94sj4zyN0CgYEA6xt9toV0x9hvtqwS
gmQ+BSlL2tiWCYuAc/ytDxG8B90Ks89ugowxC71p87JTRTTEaf3arx0a95fYHc3g
C9R84bZa94SCZeGRpNQBEPThUKbRQ/YlJ/3EBDSLmPIVEbSDswpsU0LLxkw4hQ4v
dHC8qbBpVd+obIej1FyimUeJLW8CgYEA0uksgtONs9ogBWQHABMkhoGV8hIuP6IQ
Szj+ubGwKDoNtQpJcSCjX/VesrRKAM6q28gMFRvE7UadZ46YTeQfn4GAsXYRSGBS
nqB2CcxK4mSiFB5b/+USPm9EGHnTBRbWSacIh9JHwx8/xMC80ndvgU6WObsVEE5d
P0eUC4/lnBcCgYBF1Cd1c5Po217qyZbBxZYqIEbYXCXL9fQT/wNDi4fmaf+Iwl5X
Rd43V23FpLxYvMBtnqk6A5ID4cSdrY0S1my0+V1xUJkOO33vj8w1RhY5xyI2ZkBI
7XUvro+bwKMDXDMVlU3xONCfN/o9gqYTlnxihfPzPneerHa7Vzwv/HBA3wKBgQCI
xsij6xgZS9q6RD058jAcvosEWn/9qlcQwVyIBlCsNcHP52TrZXQt9c087SiUz3IE
Z/5V7hVOnx3TG6lv0gIkCfLwoxXgLv9FeeAyyHbDzOlDTNDy6ZZkQPoTOWX9Betg
Bl/E3TzGsExFh4ysnOIGJHXN6KJnWbqlIAFFYkNQbwKBgFuT8A/sgZwNRuwswtrM
uLXIFqZTtUVqseWa770fXvPBCHjNOO6K112TFFa2rPpD76TVAGI4pCW4px8Z0axP
d7omA1q0R4SFmTQZWo9L+KICop4a42lzEru1C1K3WK0AKQQy5zrXwEErGBLFk5kh
+IavdkTWJBKuMSYVshv6Nrbf
-----END PRIVATE KEY-----"""
APP = QApplication.instance() or QApplication([])


def pump(milliseconds):
    # PySide's qWait retains the interpreter on this build. Real event-loop
    # iterations plus sleep let Python preparation and mock-server threads run.
    deadline = time.monotonic() + milliseconds / 1000
    while time.monotonic() < deadline:
        APP.processEvents()
        time.sleep(.001)


def png(width=32, height=24, fmt="PNG"):
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(0xFF507090)
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    assert image.save(buffer, fmt)
    return bytes(data)


PNG = png()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_args):
        pass

    def do_GET(self):
        self.handle_request()

    def do_POST(self):
        self.handle_request()

    def handle_request(self):
        length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(length) if length else b""
        self.server.records.append((self.command, self.path, dict(self.headers), body))
        response = self.server.response(self.command, self.path, body)
        status, headers, content, delay = response
        if delay:
            time.sleep(delay)
        try:
            self.send_response(status)
            for key, value in headers.items():
                if key != "X-Test-Close-Delimited":
                    self.send_header(key, value)
            self.send_header("Connection", "close")
            if "X-Test-Close-Delimited" not in headers:
                self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            for offset in range(0, len(content), 4096):
                self.wfile.write(content[offset:offset + 4096])
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass
        self.close_connection = True


def json_response(value, status=200, headers=None, delay=0):
    return status, headers or {"Content-Type": "application/json"}, json.dumps(value).encode(), delay


def image_response(data=PNG):
    return json_response({"data": [{"b64_json": base64.b64encode(data).decode()}]})


class NetworkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.server.daemon_threads = True
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.origin = f"http://127.0.0.1:{cls.server.server_port}"
        cls.endpoint = cls.origin + "/api/v3/images/generations"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)
        api._POOL.waitForDone(3000)

    def setUp(self):
        self.server.records = []
        self.server.response = lambda *_args: image_response()
        self.client = api.ImageClient(allow_loopback_http=True)
        self.addCleanup(self.client.shutdown)

    def track(self, operation):
        results, errors, finished = [], [], []
        operation.succeeded.connect(results.append)
        operation.failed.connect(errors.append)
        operation.finished.connect(lambda: finished.append(True))
        self.assertFalse(results or errors or finished, "operation must start after return")
        return results, errors, finished

    def wait(self, operation, tracked=None):
        tracked = tracked or self.track(operation)
        deadline = time.monotonic() + 5
        while not tracked[2] and time.monotonic() < deadline:
            pump(5)
        self.assertEqual(len(tracked[2]), 1, "exactly one final signal")
        pump(15)
        self.assertEqual(len(tracked[0]) + len(tracked[1]), 1)
        self.assertNotIn(KEY, repr(tracked))
        return tracked

    def generate(self, **changes):
        arguments = dict(endpoint=self.endpoint, api_key=KEY, model=DEFAULT_MODEL,
                         prompt="合成测试提示", images=[PNG], ratio="original")
        arguments.update(changes)
        return self.client.generate(**arguments)

    def test_probe_get_only_auth_models(self):
        self.server.response = lambda *_: json_response({"data": [{"id": "ep-custom-model"}]})
        result, errors, _ = self.wait(self.client.probe(endpoint=self.endpoint, api_key=KEY))
        self.assertFalse(errors)
        self.assertEqual(result, [{"authenticated": True, "models": ["ep-custom-model"]}])
        self.assertEqual([(r[0], r[1]) for r in self.server.records], [("GET", "/api/v3/models")])
        self.assertEqual(self.server.records[0][2]["Authorization"], "Bearer " + KEY)
        self.assertEqual(self.server.records[0][3], b"")

    def test_generation_payload_actual_image_and_one_post(self):
        result, errors, _ = self.wait(self.generate())
        self.assertFalse(errors)
        image = result[0]
        self.assertIsInstance(image, api.GeneratedImage)
        self.assertEqual((image.width, image.height, image.mime_type, image.extension), (32, 24, "image/png", "png"))
        self.assertEqual(image.data, PNG)
        self.assertNotIn("data=", repr(image))
        self.assertEqual(len(self.server.records), 1)
        method, path, headers, body = self.server.records[0]
        payload = json.loads(body)
        self.assertEqual(method, "POST")
        self.assertEqual(payload["model"], DEFAULT_MODEL)
        self.assertTrue(payload["image"].startswith("data:image/png;base64,"))
        self.assertEqual(base64.b64decode(payload["image"].split(",")[1]), PNG)
        self.assertEqual(payload["response_format"], "b64_json")
        self.assertEqual(payload["sequential_image_generation"], "disabled")
        self.assertFalse(payload["stream"])
        self.assertIs(payload["watermark"], False)
        width, height = map(int, payload["size"].split("x"))
        self.assertAlmostEqual(width / height, 4 / 3, delta=.01)
        self.assertEqual(headers["Authorization"], "Bearer " + KEY)

    def test_custom_model_uses_only_generic_fields_no_retry_or_model_switch(self):
        self.server.response = lambda *_: json_response({"error": {"message": KEY}}, status=400)
        result, errors, _ = self.wait(self.generate(model="ep-custom-123", ratio="9:16"))
        self.assertFalse(result)
        self.assertTrue(errors)
        self.assertEqual(len(self.server.records), 1)
        payload = json.loads(self.server.records[0][3])
        self.assertEqual(payload["model"], "ep-custom-123")
        self.assertEqual(set(payload), {"model", "prompt", "image", "size", "response_format", "watermark"})
        width, height = map(int, payload["size"].split("x"))
        self.assertAlmostEqual(width / height, 9 / 16, delta=.01)

    def test_every_model_and_refinement_body_explicitly_disables_watermark(self):
        # Inspect actual HTTP bodies emitted by QtNetwork, rather than mocking preparation.
        models = sorted(api._SEEDREAM4) + ["doubao-seedream-5-5-261028", api._SEEDEDIT,
                                          "ep-custom-generation", "ep-custom-refinement"]
        generic = {"model", "prompt", "image", "size", "response_format", "watermark"}
        for model in models:
            with self.subTest(model=model):
                self.server.records = []
                result, errors, _ = self.wait(self.generate(model=model))
                self.assertTrue(result)
                self.assertFalse(errors)
                self.assertEqual(len(self.server.records), 1)
                method, path, _headers, body = self.server.records[0]
                self.assertEqual((method, path), ("POST", "/api/v3/images/generations"))
                payload = json.loads(body)
                self.assertIs(payload["watermark"], False)
                self.assertEqual(payload["model"], model)
                expected = generic | ({"stream", "sequential_image_generation"}
                                      if model in api._SEEDREAM4 else set())
                self.assertEqual(set(payload), expected)

    def test_http_failures_and_redirect_never_echo_body_or_follow(self):
        for status in (301, 302, 307, 401, 403, 404, 405, 429, 500):
            with self.subTest(status=status):
                self.server.records = []
                self.server.response = lambda *_, status=status: json_response(
                    {"error": {"message": KEY}}, status=status, headers={"Location": self.origin + "/stolen"})
                result, errors, _ = self.wait(self.generate())
                self.assertFalse(result)
                self.assertEqual(len(errors), 1)
                self.assertNotIn(KEY, errors[0])
                self.assertEqual(len(self.server.records), 1)
                self.assertEqual(self.server.records[0][0], "POST")

    def test_probe_failure_never_posts(self):
        for status in (401, 403, 404, 405, 302):
            self.server.records = []
            self.server.response = lambda *_, status=status: json_response({"message": KEY}, status)
            result, errors, _ = self.wait(self.client.probe(endpoint=self.endpoint, api_key=KEY))
            self.assertFalse(result)
            self.assertTrue(errors)
            self.assertEqual([record[0] for record in self.server.records], ["GET"])

    def test_missing_key_and_unsafe_endpoints_are_deferred_failures(self):
        for changes in ({"api_key": ""}, {"api_key": KEY + "\nheader"},
                        {"endpoint": "http://example.invalid/api/images/generations"},
                        {"endpoint": "https://user:pass@example.invalid/api"},
                        {"endpoint": "https://@example.invalid/api"},
                        {"endpoint": self.endpoint + "#fragment"}):
            result, errors, _ = self.wait(self.generate(**changes))
            self.assertFalse(result)
            self.assertTrue(errors)
        self.assertEqual(self.server.records, [])
        production = api.ImageClient()
        self.addCleanup(production.shutdown)
        self.wait(production.probe(endpoint=self.endpoint, api_key=KEY))
        self.assertEqual(self.server.records, [])

    def test_noncanonical_probe_does_not_guess_or_generate(self):
        for endpoint in (self.origin + "/custom", self.endpoint + "?auth=opaque"):
            result, errors, _ = self.wait(self.client.probe(endpoint=endpoint, api_key=KEY))
            self.assertFalse(result)
            self.assertIn("鉴权未确认", errors[0])
        self.assertEqual(self.server.records, [])

    def test_bad_json_base64_bad_image_and_malicious_models(self):
        responses = [(200, {}, b"bad JSON " + KEY.encode(), 0),
                     json_response({"data": [{"b64_json": "invalid!"}]}),
                     image_response(b"not an image " + KEY.encode()),
                     json_response({"data": []}),
                     json_response({"data": [{"b64_json": base64.b64encode(PNG).decode()}] * 2})]
        for response in responses:
            self.server.response = lambda *_, response=response: response
            result, errors, _ = self.wait(self.generate())
            self.assertFalse(result)
            self.assertTrue(errors)
        self.server.response = lambda *_: json_response({"data": [{"id": KEY}]})
        result, errors, _ = self.wait(self.client.probe(endpoint=self.endpoint, api_key=KEY))
        self.assertFalse(result)
        self.assertTrue(errors)

    def test_bounded_content_length_stream_and_image_dimensions(self):
        self.server.response = lambda *_: (200, {}, b"x" * 8000, 0)
        with patch.object(api, "MAX_JSON_BYTES", 1024):
            result, errors, _ = self.wait(self.generate())
        self.assertFalse(result)
        self.assertIn("安全限制", errors[0])
        self.server.response = lambda *_: (200, {"X-Test-Close-Delimited": "yes"}, b"x" * 8000, 0)
        with patch.object(api, "MAX_JSON_BYTES", 1024):
            result, errors, _ = self.wait(self.generate())
        self.assertFalse(result)
        self.assertIn("安全限制", errors[0])
        with patch.object(api, "MAX_IMAGE_PIXELS", 100):
            result, errors, _ = self.wait(self.generate())
        self.assertFalse(result)
        self.assertIn("安全限制", errors[0])

    def test_reference_limits_formats_and_model_specific_rules(self):
        result, errors, _ = self.wait(self.generate(images=[PNG] * 15))
        self.assertFalse(result)
        self.assertTrue(errors)
        self.assertEqual(self.server.records, [])
        with patch.object(api, "MAX_INPUT_BYTES", len(PNG)):
            self.wait(self.generate(images=[PNG, PNG]))
        with patch.object(api, "MAX_IMAGE_BYTES", len(PNG) - 1):
            self.wait(self.generate())
        self.assertEqual(self.server.records, [])
        # Model capabilities now belong to the server, including known names.
        for changes in [dict(model=api._SEEDEDIT, images=[PNG, PNG]),
                        dict(model=api._SEEDEDIT, ratio="1:1"),
                        dict(model="doubao-seedream-5-5-261028", images=[PNG] * 11)]:
            result, errors, _ = self.wait(self.generate(**changes))
            self.assertTrue(result)
            self.assertFalse(errors)
        self.assertEqual(len(self.server.records), 3)
        self.wait(self.generate(model=api._SEEDEDIT))
        payload = json.loads(self.server.records[-1][3])
        self.assertEqual(payload["size"], "adaptive")
        self.assertIsInstance(payload["image"], str)
        self.assertNotIn("stream", payload)

    def test_14_references_and_path_input_freeze_order(self):
        with tempfile.TemporaryDirectory(prefix="network-input-", dir=Path(__file__).parent) as root:
            path = Path(root) / "synthetic.png"
            path.write_bytes(PNG)
            references = [path] + [PNG] * 13
            operation = self.generate(images=references)
            references.clear()
            result, errors, _ = self.wait(operation)
        self.assertFalse(errors)
        self.assertTrue(result)
        payload = json.loads(self.server.records[-1][3])
        self.assertEqual(len(payload["image"]), 14)
        self.assertEqual(base64.b64decode(payload["image"][0].split(",")[1]), PNG)

    def test_download_manager_has_no_bearer_and_redirect_is_rejected(self):
        def response(method, path, body):
            if path == "/api/v3/images/generations":
                return json_response({"data": [{"url": self.origin + "/image"}]})
            return 200, {"Content-Type": "image/jpeg"}, png(fmt="JPEG"), 0
        self.server.response = response
        result, errors, _ = self.wait(self.generate())
        self.assertFalse(errors)
        self.assertEqual(result[0].extension, "jpg")
        self.assertEqual([r[0] for r in self.server.records], ["POST", "GET"])
        self.assertNotIn("Authorization", self.server.records[1][2])
        self.server.records = []
        def redirect(method, path, body):
            if path == "/api/v3/images/generations":
                return json_response({"data": [{"url": self.origin + "/image"}]})
            return 302, {"Location": self.origin + "/leak"}, b"", 0
        self.server.response = redirect
        result, errors, _ = self.wait(self.generate())
        self.assertFalse(result)
        self.assertTrue(errors)
        self.assertEqual(len(self.server.records), 2)
        self.assertNotIn("Authorization", self.server.records[1][2])

    def test_download_insecure_remote_and_key_in_url_rejected(self):
        for url in ("http://example.invalid/image", self.origin + "/image?key=" + KEY):
            self.server.records = []
            self.server.response = lambda *_, url=url: json_response({"data": [{"url": url}]})
            result, errors, _ = self.wait(self.generate())
            self.assertFalse(result)
            self.assertTrue(errors)
            self.assertEqual(len(self.server.records), 1)

    def test_valid_png_credential_reflection_rejected_for_base64_and_download(self):
        # A real PNG with an otherwise harmless text chunk must not transport
        # reflected request credentials into the local save/backup pipeline.
        text = b"Comment\x00" + KEY.encode("ascii")
        chunk_type = b"tEXt"
        chunk = (struct.pack(">I", len(text)) + chunk_type + text
                 + struct.pack(">I", zlib.crc32(chunk_type + text)))
        reflected = PNG[:33] + chunk + PNG[33:]
        self.assertEqual(api._inspect_image(reflected, threading.Event()).width, 32)
        self.server.response = lambda *_: image_response(reflected)
        result, errors, _ = self.wait(self.generate())
        self.assertFalse(result)
        self.assertEqual(errors, ["服务返回的图片内容无效。"])

        def download_response(method, path, body):
            if path == "/api/v3/images/generations":
                return json_response({"data": [{"url": self.origin + "/reflected.png"}]})
            return 200, {"Content-Type": "image/png"}, reflected, 0
        self.server.response = download_response
        result, errors, _ = self.wait(self.generate())
        self.assertFalse(result)
        self.assertEqual(errors, ["服务返回的图片内容无效。"])

    def test_cancelled_preparation_deferred_delete_in_subprocess(self):
        # Keep this in a child process: the original parent/child ownership
        # regression aborted the interpreter rather than raising an exception.
        script = """
import sys
import unittest
sys.path.insert(0, 'tests/native')
import test_volcengine_images as n
from PySide6.QtCore import QEvent
suite = unittest.TestSuite([n.NetworkTests('test_slow_preparation_cancel_does_not_block_close_or_post')])
result = unittest.TextTestRunner().run(suite)
if not result.wasSuccessful():
    sys.exit(2)
n.APP.sendPostedEvents(None, QEvent.Type.DeferredDelete)
print('DEFERRED_DELETE_COMPLETED', flush=True)
"""
        result = subprocess.run([sys.executable, "-X", "faulthandler", "-c", script],
                                cwd=Path(__file__).resolve().parents[2],
                                capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("DEFERRED_DELETE_COMPLETED", result.stdout)

    def test_cancel_before_start_and_late_response_single_terminal(self):
        operation = self.generate()
        tracked = self.track(operation)
        operation.cancel()
        operation.cancel()
        self.wait(operation, tracked)
        self.assertEqual(self.server.records, [])
        self.server.response = lambda *_: (*image_response()[:3], .2)
        operation = self.generate()
        tracked = self.track(operation)
        while not self.server.records:
            pump(5)
        start = time.perf_counter()
        operation.cancel()
        self.assertLess(time.perf_counter() - start, .1)
        self.wait(operation, tracked)
        pump(250)
        self.assertEqual(len(tracked[2]), 1)
        self.assertEqual(tracked[0], [])

    def test_overall_timeout_and_shutdown_no_retry(self):
        self.server.response = lambda *_: (*image_response()[:3], .25)
        with patch.object(api, "TOTAL_TIMEOUT_MS", 60):
            result, errors, _ = self.wait(self.generate())
        self.assertFalse(result)
        self.assertIn("超时", errors[0])
        self.assertLessEqual(len(self.server.records), 1)
        operation = self.generate()
        tracked = self.track(operation)
        self.client.shutdown()
        self.wait(operation, tracked)
        result, errors, _ = self.wait(self.generate())
        self.assertFalse(result)
        self.assertIn("关闭", errors[0])

    def test_slow_preparation_cancel_does_not_block_close_or_post(self):
        started = threading.Event()
        def slow(parameters, cancelled):
            started.set()
            while not cancelled.wait(.005):
                pass
            raise api._SafeError("已取消。")
        with patch.object(api, "_prepare_payload", slow):
            operation = self.generate()
            tracked = self.track(operation)
            deadline = time.monotonic() + 2
            while not started.is_set() and time.monotonic() < deadline:
                pump(5)
            self.assertTrue(started.is_set())
            start = time.perf_counter()
            self.client.shutdown()
            self.assertLess(time.perf_counter() - start, .1)
            self.wait(operation, tracked)
        self.assertTrue(api._POOL.waitForDone(1000))
        self.assertEqual(self.server.records, [])

    def test_https_handshake_not_downgraded_to_loopback_http(self):
        result, errors, _ = self.wait(self.client.probe(endpoint=self.endpoint.replace("http:", "https:"), api_key=KEY))
        self.assertFalse(result)
        self.assertTrue(errors)
        self.assertEqual(self.server.records, [])
        request = QNetworkRequest()
        self.assertNotEqual(request.sslConfiguration().peerVerifyMode(), QSslSocket.PeerVerifyMode.VerifyNone)

    def test_actual_self_signed_tls_certificate_is_rejected(self):
        with tempfile.TemporaryDirectory(prefix="network-tls-", dir=Path(__file__).parent) as root:
            cert, key = Path(root) / "synthetic-cert.pem", Path(root) / "synthetic-key.pem"
            cert.write_text(TLS_CERT, encoding="ascii")
            key.write_text(TLS_KEY, encoding="ascii")
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(cert, key)
            server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
            server.daemon_threads = True
            server.records = []
            server.response = lambda *_: json_response({"data": [{"id": "ep-test"}]})
            server.socket = context.wrap_socket(server.socket, server_side=True)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                endpoint = f"https://127.0.0.1:{server.server_port}/api/v3/images/generations"
                result, errors, _ = self.wait(self.client.probe(endpoint=endpoint, api_key=KEY))
                self.assertFalse(result)
                self.assertIn("TLS", errors[0])
                self.assertEqual(server.records, [])
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=2)

    def test_prompt_assembly_does_not_mutate_or_repeat(self):
        prompt, style = "  新增花朵  ", "  柔和光影  "
        first = api.build_prompt("beautify", prompt, style)
        self.assertEqual(first.count("柔和光影"), 1)
        self.assertEqual(first.count("新增花朵"), 1)
        self.assertEqual(first, api.build_prompt("beautify", prompt, style))
        self.assertIn("主参考图", api.build_prompt("reference", prompt, ""))
        self.assertEqual(prompt, "  新增花朵  ")


if __name__ == "__main__":
    unittest.main()
