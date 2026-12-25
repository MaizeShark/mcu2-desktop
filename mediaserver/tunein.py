"""TuneIn's public OPML directory (opml.radiotime.com), as the stand-in's source of stations.

Browse, search and tune requests return JSON; results are cached in memory and (when a cache
directory is given) on disk, and requests are spaced out: the stand-in is one client, not a crawler.
A generic User-Agent, no account, no location: TuneIn picks "local" stations by the PC's address.
"""
import json
import os
import re
import threading
import time
import urllib.parse
import urllib.request

BASE = "https://opml.radiotime.com/"
USER_AGENT = "mcu2-desktop-media-stand-in/1"
MIN_INTERVAL = 0.25       # seconds between requests
TTL_BROWSE = 15 * 60
TTL_TUNE = 60


class TuneIn:
    def __init__(self, cache_dir=None, opener=None):
        self.cache_dir = cache_dir
        self.opener = opener or self._fetch
        self.memory = {}
        self.lock = threading.Lock()
        self.last = 0.0

    def _fetch(self, url):
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(request, timeout=15) as response:
            return response.read()

    def _get(self, url, ttl):
        now = time.time()
        hit = self.memory.get(url)
        if hit and hit[0] > now:
            return hit[1]
        path = None
        if self.cache_dir:
            os.makedirs(self.cache_dir, exist_ok=True)
            path = os.path.join(self.cache_dir, re.sub(r"[^A-Za-z0-9._=-]", "_", url[len(BASE):])[:180])
            if os.path.exists(path) and now - os.path.getmtime(path) < ttl:
                with open(path, "rb") as f:
                    data = f.read()
                self.memory[url] = (now + ttl, data)
                return data
        with self.lock:
            wait = self.last + MIN_INTERVAL - time.time()
            if wait > 0:
                time.sleep(wait)
            try:
                data = self.opener(url)
            finally:
                self.last = time.time()
        self.memory[url] = (now + ttl, data)
        if path:
            with open(path, "wb") as f:
                f.write(data)
        return data

    def _json(self, query, ttl=TTL_BROWSE):
        url = BASE + query + ("&" if "?" in query else "?") + "render=json"
        data = self._get(url, ttl)
        try:
            return json.loads(data.decode("utf-8", "replace"))
        except ValueError:
            return {"head": {"status": "500"}, "body": []}

    # --- browsing ---------------------------------------------------------------------------------

    @staticmethod
    def _item(o):
        """One outline as {kind, id, text, subtext, image}; kind: station, link, text."""
        guide = o.get("guide_id") or ""
        image = o.get("image") or ""
        if image.startswith("http://"):
            image = "https://" + image[len("http://"):]
        kind = "text"
        if o.get("type") == "audio" and guide:
            kind = "station"
        elif o.get("type") == "link" and (guide or o.get("key") or o.get("URL")):
            kind = "link"
        text = o.get("text") or ""
        return {"kind": kind, "id": guide, "key": o.get("key") or "", "text": text,
                "subtext": o.get("subtext") or "", "image": image,
                "url": o.get("URL") or "", "now_playing": o.get("current_track") or "",
                "is_topic": o.get("item") == "topic"}

    @classmethod
    def _sections(cls, body, title):
        """Split a result into sections [{title, items}]: a header with children is a section, loose items
        are collected in one (named TITLE when it's the only one)."""
        sections, loose = [], []
        for o in body:
            if isinstance(o.get("children"), list):
                items = [cls._item(c) for c in o["children"]]
                items = [i for i in items if i["kind"] != "text" or i["text"]]
                sections.append({"title": o.get("text") or "", "key": o.get("key") or "", "items": items})
            else:
                i = cls._item(o)
                if i["kind"] != "text":
                    loose.append(i)
        if loose:
            sections.insert(0, {"title": "" if not sections else "", "key": "", "items": loose})
        return sections

    def browse(self, node):
        """Children of NODE: "" the top, "c=music" style keys, or a guide id (c57943, g22, r0, m123, p1...)
        -> {"title": str, "sections": [...]}."""
        if not node:
            query = "Browse.ashx?"
        elif node.startswith("c="):
            query = "Browse.ashx?" + urllib.parse.urlencode({"c": node[2:]})
        else:
            query = "Browse.ashx?" + urllib.parse.urlencode({"id": node})
        query = query.rstrip("?")
        doc = self._json(query)
        title = (doc.get("head") or {}).get("title") or ""
        return {"title": title, "sections": self._sections(doc.get("body") or [], title)}

    def search(self, text):
        doc = self._json("Search.ashx?" + urllib.parse.urlencode({"query": text}), ttl=TTL_TUNE * 5)
        return {"title": (doc.get("head") or {}).get("title") or "",
                "sections": self._sections(doc.get("body") or [], "")}

    def describe(self, guide_id):
        """Name, subtext, image of one station/topic (for a track entity asked for by id alone)."""
        doc = self._json("Describe.ashx?" + urllib.parse.urlencode({"id": guide_id}))
        for o in doc.get("body") or []:
            for c in [o] + (o.get("children") or []):
                if c.get("guide_id") == guide_id or c.get("name") or c.get("text"):
                    return {"text": c.get("name") or c.get("text") or guide_id,
                            "subtext": c.get("slogan") or c.get("subtext") or "",
                            "image": (c.get("logo") or c.get("image") or "").replace("http://", "https://")}
        return {"text": guide_id, "subtext": "", "image": ""}

    # --- tuning -----------------------------------------------------------------------------------

    def streams(self, guide_id):
        """Playable stream URLs for GUIDE_ID, best first (reliability, bitrate); playlist files
        (.m3u/.pls) are opened to find the stream inside."""
        doc = self._json("Tune.ashx?" + urllib.parse.urlencode({"id": guide_id}), ttl=TTL_TUNE)
        found = []
        for o in doc.get("body") or []:
            if o.get("element") == "audio" and o.get("url"):
                found.append((-(o.get("reliability") or 0), -(o.get("bitrate") or 0), o["url"], o.get("playlist_type")))
        found.sort()
        out = []
        for _, _, url, kind in found:
            out += self.expand_playlist(url, kind)
        return out

    def expand_playlist(self, url, kind=None):
        low = url.lower().split("?")[0]
        if kind not in ("m3u", "pls") and not low.endswith((".m3u", ".pls")):
            return [url]
        try:
            text = self._get(url, TTL_TUNE).decode("utf-8", "replace")
        except Exception:
            return []
        urls = []
        for line in text.splitlines():
            line = line.strip()
            if line.lower().startswith("file") and "=" in line and low.endswith(".pls") or kind == "pls" and line.lower().startswith("file"):
                line = line.split("=", 1)[1].strip()
            if line.startswith(("http://", "https://")):
                urls.append(line)
        return urls
