#!/usr/bin/env python3
"""Tests for the media server stand-in, without the firmware and without internet:
a hand-built descriptor for pbschema, a fake TuneIn, the API's pages and the HTTP server's routes.

  python3 mediaserver/test_mediaserver.py
"""
import json
import os
import sys
import threading
import unittest
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import media_server  # noqa: E402
import pbschema  # noqa: E402
import tesla_api  # noqa: E402
import tunein  # noqa: E402


def ld(num, data):
    """A length-delimited field."""
    return pbschema.put_varint(num << 3 | 2) + pbschema.put_varint(len(data)) + data


def vi(num, value):
    return pbschema.put_varint(num << 3) + pbschema.put_varint(value)


def field(name, num, type_, label=1, type_name=""):
    d = ld(1, name.encode()) + vi(3, num) + vi(4, label) + vi(5, type_)
    return ld(2, d + (ld(6, type_name.encode()) if type_name else b""))


def descriptor():
    """tesla-media-api/v1/t.proto: message Inner {string key = 1}, message Outer {Inner inner = 1; repeated Inner more = 2;
    oneof-less int32 n = 3; bool ok = 4}."""
    inner = ld(4, ld(1, b"Inner") + field("key", 1, pbschema.T_STRING))
    outer = ld(4, ld(1, b"Outer") + field("inner", 1, pbschema.T_MESSAGE, type_name=".test.v1.Inner") +
               field("more", 2, pbschema.T_MESSAGE, 3, ".test.v1.Inner") + field("n", 3, pbschema.T_INT32) +
               field("ok", 4, pbschema.T_BOOL))
    return ld(1, b"tesla-media-api/v1/t.proto") + ld(2, b"test.v1") + inner + outer


SAMPLE = {
    "Browse.ashx": {"head": {"title": "Browse"}, "body": [
        {"element": "outline", "type": "link", "text": "Music", "URL": "x", "key": "music", "guide_id": "c57943"},
        {"element": "outline", "type": "link", "text": "Talk", "URL": "x", "key": "talk", "guide_id": "c57922"}]},
    "Search.ashx": {"head": {"title": "Search"}, "body": [
        {"element": "outline", "type": "audio", "text": "Jazz FM", "guide_id": "s1", "subtext": "Smooth",
         "image": "http://cdn.example/jazz.png"},
        {"element": "outline", "type": "link", "text": "Jazz genre", "guide_id": "g1", "URL": "x"}]},
    "Tune.ashx": {"head": {"status": "200"}, "body": [
        {"element": "audio", "url": "http://a.example/low.mp3", "reliability": 50, "bitrate": 64},
        {"element": "audio", "url": "http://b.example/list.pls", "reliability": 90, "bitrate": 128, "playlist_type": "pls"}]},
    "Describe.ashx": {"head": {"status": "200"}, "body": [
        {"element": "station", "guide_id": "s1", "name": "Jazz FM", "slogan": "Smooth", "logo": "http://cdn.example/jazz.png"}]},
}


def fake_open(url):
    if url.endswith(".pls"):
        return b"[playlist]\nFile1=http://c.example/stream.mp3\nTitle1=x\n"
    for name, doc in SAMPLE.items():
        if "/" + name in url:
            return json.dumps(doc).encode()
    raise OSError("unexpected request " + url)


class PbSchema(unittest.TestCase):
    def test_roundtrip(self):
        s = pbschema.Schema({"tesla-media-api/v1/t.proto": descriptor()})
        msg = {"inner": {"key": "a"}, "more": [{"key": "b"}, {"key": "c"}], "n": -5, "ok": True}
        data = s.encode("test.v1.Outer", msg)
        self.assertEqual(s.decode("test.v1.Outer", data), msg)

    def test_carve(self):
        blob = descriptor()
        found = pbschema.carve(b"\x00junk" * 20 + blob + b"\xff" * 30)
        self.assertEqual(list(found), ["tesla-media-api/v1/t.proto"])
        self.assertEqual(found["tesla-media-api/v1/t.proto"], blob)


class TuneInSource(unittest.TestCase):
    def setUp(self):
        self.t = tunein.TuneIn(opener=fake_open)
        tunein.MIN_INTERVAL = 0

    def test_browse(self):
        r = self.t.browse("")
        self.assertEqual([i["text"] for i in r["sections"][0]["items"]], ["Music", "Talk"])

    def test_search_marks_stations_and_uses_https_images(self):
        items = self.t.search("jazz")["sections"][0]["items"]
        self.assertEqual([i["kind"] for i in items], ["station", "link"])
        self.assertEqual(items[0]["image"], "https://cdn.example/jazz.png")

    def test_streams_best_first_with_playlist_expanded(self):
        self.assertEqual(self.t.streams("s1"), ["http://c.example/stream.mp3", "http://a.example/low.mp3"])


class Pages(unittest.TestCase):
    def setUp(self):
        tunein.MIN_INTERVAL = 0
        self.api = tesla_api.Api(None, 4567, tunein.TuneIn(opener=fake_open), lambda *a: None)

    def test_configs_announce_one_service_with_a_stable_version(self):
        a, b = self.api.rpc_configs({}), self.api.rpc_configs({})
        self.assertEqual(a["config_version"], b["config_version"])
        services = a["cold_config"]["media_service"]["media_services"]
        # the built-in sources have to be listed too, or the source menu loses them
        kinds = [next(iter(m)) for m in services]
        for k in ("built_in_spotify_media_service", "built_in_bluetooth_media_service",
                  "built_in_terrestrial_radio_media_service", "built_in_usb_media"):
            self.assertIn(k, kinds)
        svc = next(m["server_media_service"] for m in services if "server_media_service" in m)
        self.assertEqual((svc["id"], svc["name"]), ("TuneIn", "TuneIn"))
        self.assertTrue(all(v == "http://127.0.0.1:4567/icon/tunein.png" for v in svc["icon"].values()))

    def test_root_page_is_left_tabs(self):
        out = self.api.rpc_page_visit({"current_page_id": {"key": tesla_api.ROOT_PAGE}})["entity_payload_container"]["entities"]
        self.assertTrue(any("page_model" in e and "left_tabs_page" in json.dumps(e) for e in out))

    def test_station_page_visit_gives_track_and_stream_source(self):
        tid = self.api.track_id("s1")
        req = {"current_page_id": {"key": tesla_api.SERVICE, "entity_page_id": {"entity_id": {"track_id": tid}}}}
        out = self.api.rpc_page_visit(req)["entity_payload_container"]["entities"]
        sources = [e["track_source"] for e in out if "track_source" in e]
        self.assertEqual(len(sources), 1)
        self.assertTrue(sources[0]["playable"])
        self.assertEqual(sources[0]["url"], "http://127.0.0.1:4567/stream/s1")
        self.assertTrue(any("track" in e for e in out))

    def test_search_gives_a_list_of_stations_only(self):
        out = self.api.rpc_page_visit({"current_page_id": {"search_page_id": {"search_query": {"query": "jazz"}}}})
        ents = out["entity_payload_container"]["entities"]
        lists = [e["list"] for e in ents if "list" in e]
        self.assertEqual(lists[0]["total_item_count"], 1)
        self.assertTrue(any("search_result" in e for e in ents))


class Server(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tunein.MIN_INTERVAL = 0
        cls.srv = media_server.Server(("127.0.0.1", 0), media_server.Handler)
        cls.port = cls.srv.server_address[1]
        cls.srv.app = tesla_api.Api(None, cls.port, tunein.TuneIn(opener=fake_open), lambda *a: None)
        media_server.log = lambda *a: None
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def open(self, path, method="GET"):
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a, **k):
                return None
        opener = urllib.request.build_opener(NoRedirect)
        return opener.open(urllib.request.Request("http://127.0.0.1:%d%s" % (self.port, path), method=method,
                                                  data=b"" if method == "POST" else None))

    def test_configs_json_points_at_this_server(self):
        doc = json.load(self.open("/media/media_server_configs.json"))
        self.assertTrue(doc["useMediaServer"])
        self.assertEqual(doc["prodURL"]["default"], "http://127.0.0.1:%d" % self.port)

    def test_jwt(self):
        self.assertIn("token", json.load(self.open("/vehicles/x/jwt_token?uuid=%27music%27", "POST")))

    def test_stream_redirects_to_the_best_stream(self):
        try:
            self.open("/stream/s1")
            self.fail("no redirect")
        except urllib.error.HTTPError as e:
            self.assertEqual(e.code, 302)
            self.assertEqual(e.headers["Location"], "http://c.example/stream.mp3")

    def test_unknown_path_is_404(self):
        with self.assertRaises(urllib.error.HTTPError) as c:
            self.open("/nope")
        self.assertEqual(c.exception.code, 404)


if __name__ == "__main__":
    unittest.main()
