"""A fake GeoDanmark WFS for the S2 tests: replaces `orens.fetch.wms.urlopen` (the only way O-Rens goes out to the
network) and answers GetFeature requests with GeoJSON pages of the road lines that touch the requested box.
No network is used."""
import io
import json
import urllib.parse

FAKE_KEY = "fake-datafordeler-key-456"


def road(fid, *pts, cls=("Vej", "Lille vej"), status="Gældende", z=10.0):
    """A GeoDanmark `vejmidte` feature: a line through `pts` (x, y) or (x, y, z) at height z where not given."""
    coords = [[float(p[0]), float(p[1]), float(p[2] if len(p) > 2 else z)] for p in pts]
    return {"type": "Feature", "id": fid, "geometry": {"type": "LineString", "coordinates": coords},
            "properties": {"vejmidtetype": cls[0], "vejkategori": cls[1], "status": status}}


def _positions(c):
    return [c] if isinstance(c[0], (int, float)) else [p for part in c for p in _positions(part)]


def _touches(f, box):
    pts = _positions(f["geometry"]["coordinates"])
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs) <= box[2] and max(xs) >= box[0] and min(ys) <= box[3] and max(ys) >= box[1]


class FakeWfs:
    """`features`: the vejmidte features of the whole world. `requests`: the parsed query of each request.
    `failures`: exceptions used, in order, for the next requests."""

    def __init__(self, features=()):
        self.features = list(features)
        self.requests = []
        self.failures = []

    def __call__(self, url, timeout):
        parts = urllib.parse.urlsplit(url)
        q = dict(urllib.parse.parse_qsl(parts.query))
        q["_url"] = f"{parts.scheme}://{parts.netloc}{parts.path}"
        self.requests.append(q)
        if self.failures:
            raise self.failures.pop(0)
        assert q["typeNames"] == "geodkv_v001:vejmidte_current", q["typeNames"]
        box = [float(v) for v in q["bbox"].split(",")[:4]]
        feats = [f for f in self.features if _touches(f, box)]
        start, count = int(q["startIndex"]), int(q["count"])
        page = feats[start:start + count]
        doc = {"type": "FeatureCollection", "features": page, "numberReturned": len(page),
               "numberMatched": len(feats)}
        return io.BytesIO(json.dumps(doc).encode())
