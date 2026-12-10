"""A fake Datafordeler WMS for the S1 tests: replaces `orens.fetch.wms.urlopen` (the only way O-Rens goes out to the
network) and answers GetMap requests with real PNG tiles. No network is used."""
import io
import urllib.error
import urllib.parse

import numpy as np
from PIL import Image

FAKE_KEY = "fake-datafordeler-key-123"


def png_bytes(w=512, h=512, value=200):
    buf = io.BytesIO()
    Image.fromarray(np.full((h, w, 3), value, np.uint8)).save(buf, format="PNG")
    return buf.getvalue()


class _Response:
    def __init__(self, data):
        self._buf = io.BytesIO(data)

    def read(self, n=-1):
        return self._buf.read(n)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeWms:
    """Call log in `requests` (the parsed query of each request). `failures` is a list of exceptions or byte strings
    used, in order, for the next requests instead of a good tile."""

    def __init__(self):
        self.requests = []
        self.failures = []
        self._tile = png_bytes()

    def __call__(self, url, timeout):
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        self.requests.append(q)
        if self.failures:
            f = self.failures.pop(0)
            if isinstance(f, BaseException):
                raise f
            return _Response(f)
        return _Response(self._tile)


def http_error(code):
    return urllib.error.HTTPError("https://wms.example/", code, "error", {}, None)


def network_error():
    return urllib.error.URLError("connection refused")
