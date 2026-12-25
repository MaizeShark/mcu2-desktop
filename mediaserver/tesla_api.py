"""The car's media API (tesla.media.api.v1.rpcs.*) with TuneIn behind it (work in progress)."""
import json
import time
import urllib.parse

P = "tesla.media.api.v1."
# the source type: the firmware keys its TuneIn launcher icon (bottom bar) and name tables by "TuneIn"
SERVICE = "TuneIn"
NODE_TYPE = "node"        # type_key of the grouping (category) configs
STATION_TYPE = "station"  # type_key of the track (station/show) configs
ROOT_PAGE = "tunein-home1"
NODE_PAGE = "tunein-n1"
SEARCH_PAGE = "tunein-search"


def ts(seconds):
    return {"seconds": int(seconds)}


def node_of(item):
    """The browse node a link leads to."""
    if item["id"]:
        return item["id"]
    if item["key"]:
        return "c=" + item["key"]
    q = urllib.parse.parse_qs(urllib.parse.urlparse(item["url"]).query)
    if "c" in q:
        return "c=" + q["c"][0]
    return (q.get("id") or [""])[0]


class Api:
    request_types = {"auth": P + "rpcs.auth.Request", "configs": P + "rpcs.configs.Request",
                     "report": P + "rpcs.entities.report.Request", "page-visit": P + "rpcs.entities.pagevisit.Request",
                     "like": P + "rpcs.entities.like.Request", "music-image": P + "rpcs.entities.musicimage.Request"}
    response_types = {"auth": P + "rpcs.auth.Response", "configs": P + "rpcs.configs.Response",
                      "report": P + "rpcs.entities.report.Response", "page-visit": P + "rpcs.entities.pagevisit.Response",
                      "like": P + "rpcs.entities.like.Response", "music-image": P + "rpcs.entities.musicimage.Response"}

    def __init__(self, schema, port, tunein, log=print):
        self.schema = schema
        self.port = port
        self.rootfs = None   # media_server.py: where /icon/ files come from
        self.tunein = tunein
        self.log = log
        self.start = int(time.time())  # constant config/payload version: a new one makes the client reset its pages

    # --- small builders ---------------------------------------------------------------------------

    def payload(self, **kw):
        now = time.time()
        d = {"cache_config": {"version": {"timestamp": ts(self.start)}, "cache_expiry_time": ts(now + 3600)},
             "service_account_key": SERVICE}
        d.update(kw)
        return d

    @staticmethod
    def cfg(type_key):
        return {"service_account_key": SERVICE, "type_key": type_key}

    def grouping_id(self, node):
        return {"key": node or "root", "config_id": self.cfg(NODE_TYPE)}

    def track_id(self, guide):
        return {"key": guide, "config_id": self.cfg(STATION_TYPE)}

    @staticmethod
    def list_id(key, entity=None, search=None):
        out = {"list_key": key, "service_account_key": SERVICE}
        if entity:
            out["entity_id"] = {"grouping_id": entity}
        if search is not None:
            out["search_query"] = {"query": search}
        return out

    def icon(self):
        """The source menu's icon: the firmware's own TuneIn icon, which media_server.py serves from the image."""
        url = "http://127.0.0.1:%d/icon/tunein.png" % self.port
        return {k: url for k in ("light_theme_image_url", "dark_theme_image_url",
                                 "light_theme_image_url_active", "dark_theme_image_url_active")}

    def service_entity(self):
        return {"name": "TuneIn", "service_account_key": SERVICE, "service_id": SERVICE, "type_key": SERVICE,
                "root_page_key": ROOT_PAGE, "supported_search_types": ["stations", "radio"], "icon": self.icon()}

    def entity_configs(self):
        return {"grouping_configs": {"page_key": NODE_PAGE},
                "track_configs": {"page_key": "", "playback_key": SERVICE}}

    # --- rpcs -------------------------------------------------------------------------------------

    def rpc_auth(self, req):
        return {"media_access_token": "stand-in-access", "media_access_token_duration": 86400,
                "media_access_token_refresh_seconds": 43200, "media_refresh_token": "stand-in-refresh"}

    def rpc_report(self, req):
        return {}

    def rpc_like(self, req):
        return {}

    def rpc_music_image(self, req):
        return {}

    def rpc_configs(self, req):
        now = self.start
        svc = {"id": SERVICE, "name": "TuneIn", "root_page_key": ROOT_PAGE, "search_page_key": SEARCH_PAGE,
               "logged_out_service_account_key": SERVICE, "entity_configs": self.entity_configs(),
               "icon": self.icon(),
               }
        return {"config_version": {"fingerprint": "stand-in-%d" % now, "version": now},
                # The list is the whole source menu: the car's built-in sources stay only if they are named here
                # too (Tesla's own config lists them); with TuneIn alone, Spotify, Bluetooth and radio vanished.
                "cold_config": {"media_service": {"media_services": [
                    {"built_in_terrestrial_radio_media_service": {}},
                    {"built_in_spotify_media_service": {"name": "Spotify"}},
                    {"built_in_slacker_media_service": {}},
                    {"server_media_service": svc},
                    {"built_in_bluetooth_media_service": {}},
                    {"built_in_usb_media": {}}]}},
                "hot_config": {},
                "entity_payload_container": {"entities": [self.payload(media_service=self.service_entity())] +
                                             self.config_entities()}}

    def tab(self, title, node):
        return {"title": title, "endpoint": {"service_page_model_endpoint": {
            "page_id": {"key": "%s:%s" % (NODE_PAGE, node), "service_id": SERVICE, "service_account_key": SERVICE}}}}

    def root_tabs(self):
        return {"tabs": [self.tab("Browse", "root")]}

    def config_entities(self):
        return [
            self.payload(grouping_configs={"grouping_configs_id": self.cfg(NODE_TYPE), "type_name": "Category",
                                           "service_and_type_name": "TuneIn category",
                                           "display_style": {"shape": "square", "size": "large"},
                                           "page_key": NODE_PAGE}),
            self.payload(track_configs={"track_configs_id": self.cfg(STATION_TYPE), "type_name": "Station",
                                        "service_and_type_name": "TuneIn station",
                                        "display_style": {"shape": "square", "size": "large"},
                                        "service_id": SERVICE, "playback_key": SERVICE,
                                        # not "songs"/"podcasts": there TuneIn's stations pushed Spotify's results out
                                        "appears_on_search_tabs": ["stations", "radio"]}),
            self.generic_page(),
            self.payload(page_model={"page_key": SEARCH_PAGE, "default_page_model": {"search_result_page": {"hack": True}}}),
        ]

    def rpc_page_visit(self, req):
        out = []
        page = req.get("current_page_id") or {}
        pid = req.get("page_id") or {}
        key = page.get("key") or ""
        self.log("page visit: current=%s page_id=%s queries=%d" % (json.dumps(page), json.dumps(pid), len((req.get("entity_queries") or {}).get("entity_queries", []))))
        if key == ROOT_PAGE:
            out += self.root_page()
        elif key.startswith(NODE_PAGE + ":"):
            out += self.node_page(key)
        sq = (page.get("search_page_id") or {}).get("search_query")
        if sq is not None:
            out += self.search_page(sq.get("query") or "")
        tid = ((page.get("entity_page_id") or {}).get("entity_id") or {}).get("track_id")
        if tid:
            out += self.track_page(tid)
        gid = ((page.get("entity_page_id") or {}).get("entity_id") or {}).get("grouping_id")
        if gid:
            out += self.entity_page(gid)
        for q in (req.get("entity_queries") or {}).get("entity_queries", []):
            out += self.resolve(q)
        return {"entity_payload_container": {"entities": out}}

    # --- pages ------------------------------------------------------------------------------------

    def root_page(self):
        tabs = [self.tab("Browse", "root"), self.tab("Local Radio", "c=local"), self.tab("Music", "c=music"),
                self.tab("Talk", "c=talk"), self.tab("Sports", "c=sports"), self.tab("Podcasts", "c=podcast")]
        model = {"page_key": ROOT_PAGE, "default_page_model": {"left_tabs_page": {"header": {"titled_header": {"title": "TuneIn"}}, "tabs": tabs}}}
        return [self.payload(page_model=model)] + self.node_page("%s:root" % NODE_PAGE)

    def node_page(self, key):
        node = key.split(":", 1)[1]
        data = self.tunein.browse("" if node == "root" else node)
        shelves, out = [], []
        for i, sec in enumerate(data["sections"]):
            lkey = "b:%s:%d" % (node, i)
            lst, ents = self.make_list(lkey, sec["items"])
            out += [lst] + ents
            stations = any(x["kind"] == "station" for x in sec["items"])
            shelves.append({("vertical_list_shelf" if stations else "tiled_list_shelf"): {
                "title": sec["title"], "contents_list_id": self.list_id(lkey), "items_to_fetch_initially": 25, "max_rows_displayed": 4, "items_to_fetch_continuation": 25,
                "max_items_displayed": 50, "on_click": "PLAY" if stations else "BROWSE"}})
        model = {"page_key": key, "default_page_model": {"shelf_page": {
            "header": {"titled_header": {"title": data["title"] or "TuneIn"}}, "shelves": shelves}}}
        return [self.payload(page_model=model)] + out

    def track_page(self, tid):
        """A station to play: its track entity and the source (a redirect on this server to the current stream)."""
        guide = tid["key"]
        try:
            meta = self.tunein.describe(guide)
        except Exception as e:
            self.log("describe %s failed: %r" % (guide, e))
            meta = {"text": guide, "subtext": "", "image": ""}
        trk = self.track_entity({"id": guide, "text": meta["text"], "subtext": meta["subtext"], "image": meta["image"]})
        src = self.payload(track_source={"track_id": tid, "playable": True, "url": "http://127.0.0.1:%d/stream/%s" % (self.port, guide),
                                         "playback_options": {"gstreamer": {}}})
        return [trk, src]

    def search_page(self, text):
        """Stations (and podcasts) matching TEXT, as one shelf of the search result page."""
        try:
            items = [x for x in self.tunein.search(text)["sections"] for x in x["items"]] if text.strip() else []
        except OSError as e:            # TuneIn unreachable: the other sources' results still show
            self.log("search: TuneIn failed: %s" % e)
            items = []
        items = [x for x in items if x["kind"] == "station"][:30]
        lst, ents = self.make_list("search", items, search=text)
        # The client shows only the sources a shelf names (MediaSearchSession takes the shelves' media_service_ids as
        # the list of sources to show), so the built-in ones each get an empty shelf: their own results (Spotify's
        # search, USB, radio) come from the car. With TuneIn's shelf alone, Spotify's results were dropped.
        res = self.payload(search_result={"query": {"query": text}, "shelves": [
            {"media_service_id": {"spotify": {}}},
            {"entity_type": "station", "contents_list_id": self.list_id("search", search=text),
             "media_service_id": {"service_id": SERVICE}},
            {"media_service_id": {"slacker": {}}},
            {"media_service_id": {"usb": {}}},
            {"media_service_id": {"radio": {"fm": {}}}}]})
        return [res, lst] + ents

    SLOTS = 6

    def generic_page(self):
        """The page every browse node uses: per section a tiled and a vertical list slot (the empty one stays hidden)."""
        shelves = []
        for i in range(self.SLOTS):
            shelves.append({"tiled_list_shelf": {"contents_list_id": self.list_id("t%d" % i), "items_to_fetch_initially": 25,
                            "max_rows_displayed": 4, "items_to_fetch_continuation": 25, "max_items_displayed": 50, "on_click": "BROWSE"}})
            shelves.append({"vertical_list_shelf": {"contents_list_id": self.list_id("v%d" % i), "items_to_fetch_initially": 25,
                            "items_to_fetch_continuation": 25, "max_items_displayed": 50, "on_click": "PLAY"}})
        model = {"page_key": NODE_PAGE, "default_page_model": {"shelf_page": {"shelves": shelves}}}
        return self.payload(page_model=model)

    def entity_page(self, gid):
        node = gid["key"]
        data = self.tunein.browse("" if node == "root" else node)
        out = [self.generic_page(), self.payload(grouping={"grouping_id": gid, "service_account_key": SERVICE, "type": NODE_TYPE,
                                                           "title": data["title"] or node})]
        for i, sec in enumerate(data["sections"][:self.SLOTS]):
            stations = any(x["kind"] == "station" for x in sec["items"])
            key = ("v%d" if stations else "t%d") % i
            lst, ents = self.make_list(key, sec["items"], entity=gid)
            out += [lst] + ents
        for i in range(self.SLOTS):  # empty lists for the unused slots
            used = i < len(data["sections"])
            stations = used and any(x["kind"] == "station" for x in data["sections"][i]["items"])
            for key, on in (("t%d" % i, used and not stations), ("v%d" % i, used and stations)):
                if not on:
                    out.append(self.payload(list={"list_id": self.list_id(key, gid), "total_item_count": 0}))
        return out

    def make_list(self, key, items, title="", entity=None, search=None):
        ents, entries = [], []
        for i, it in enumerate(items):
            if it["kind"] == "station":
                eid = {"track_id": self.track_id(it["id"])}
                ents.append(self.track_entity(it))
            else:
                eid = {"grouping_id": self.grouping_id(node_of(it))}
                ents.append(self.payload(grouping={"grouping_id": self.grouping_id(node_of(it)), "service_account_key": SERVICE,
                                                   "type": NODE_TYPE, "title": it["text"], "subtitle": it["subtext"],
                                                   "image_url": it["image"]}))
            entries.append({"entity_id": eid, "index": str(i)})
            content = {"entity_id": eid}
            if it["kind"] == "station":
                content["play_in_list"] = self.list_id(key, entity, search)
            ents.append(self.payload(list_item={"list_item_id": {"list_id": self.list_id(key, entity, search), "index": str(i)},
                                                "content": content}))
        lst = self.payload(list={"list_id": self.list_id(key, entity, search), "title": title, "total_item_count": len(entries),
                                 "list_items": entries})
        return lst, ents

    def track_entity(self, it):
        return self.payload(track={"track_id": self.track_id(it["id"]), "service_account_key": SERVICE, "type": STATION_TYPE,
                                   "title": it["text"], "subtitle": it["subtext"], "image_url": it["image"],
                                   "artist_name": it["subtext"], "playable": "playable", "is_live": True,
                                   "update_metadata_from_stream": True})

    # --- queries ----------------------------------------------------------------------------------

    def resolve(self, q):
        kind = next(iter(q), None)
        body = q.get(kind) or {}
        fn = getattr(self, "q_" + str(kind), None)
        if not fn:
            self.log("unhandled query: %s %s" % (kind, json.dumps(body)[:500]))
            return []
        return fn(body)

    def q_page_model_query(self, q):
        self.log("page model query %s" % json.dumps(q))
        return []

    def q_list_query(self, q):
        key = (q.get("list_id") or {}).get("list_key") or ""
        self.log("list query %s" % key)
        parts = key.split(":")
        if parts[0] == "b" and len(parts) == 3:
            node = "" if parts[1] == "root" else parts[1]
            sec = int(parts[2])
            data = self.tunein.browse(node)
            items = data["sections"][sec]["items"] if sec < len(data["sections"]) else []
            lst, ents = self.make_list(key, items)
            return [lst] + ents
        return []
