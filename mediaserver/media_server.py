#!/usr/bin/env python3
"""A local stand-in for Tesla's media server (Model 3, firmware 2023.12.1.1): TuneIn in the media app.

QtCar's media library talks protobuf over HTTP to Tesla's media server. This answers on
127.0.0.1:4567 (the car's mothership host name points here: tools/start.sh) with the same
messages, built from TuneIn's public directory. See mediaserver/README.md.

  python3 media_server.py --rootfs ROOTFS      carve the schemas from ROOTFS' media library, if
                                               needed, and serve (ROOTFS: the chroot or sandbox rootfs)
"""
import argparse
import hashlib
import http.server
import json
import re
import urllib.parse
import os
import socketserver
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pbschema  # noqa: E402
import tesla_api  # noqa: E402
import tunein  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
LOG_LOCK = threading.Lock()


def log(msg):
    with LOG_LOCK:
        print(time.strftime("%H:%M:%S ") + msg, flush=True)


def jsonable(x):
    if isinstance(x, bytes):
        return "bytes:" + x.hex()
    raise TypeError(type(x))


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "media-stand-in"

    def log_message(self, fmt, *args):
        pass

    def reply(self, code, body=b"", ctype="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def handle_any(self):
        try:
            self.handle_request()
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception:
            import traceback
            log("request failed: " + traceback.format_exc())
            try:
                self.reply(500)
            except OSError:
                pass

    def handle_request(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n) if n else b""
        app = self.server.app
        path = self.path
        log("%s %s (%d bytes) %s" % (self.command, path, len(body), {k: v for k, v in self.headers.items() if k.lower() not in ("accept-encoding", "connection", "host", "user-agent", "accept-language", "content-length")}))
        if path.startswith("/media/media_server_configs.json"):
            url = "http://127.0.0.1:%d" % app.port
            return self.reply(200, json.dumps({"useMediaServer": True, "prodURL": {"default": url}, "stagingURL": {"default": url}, "devURL": {"default": url}}).encode())
        if path.startswith("/v1/") and body:
            name = {"auth": "tesla.media.api.v1.rpcs.auth.Request", "configs": "tesla.media.api.v1.rpcs.configs.Request",
                    "report": "tesla.media.api.v1.rpcs.entities.report.Request",
                    "page-visit": "tesla.media.api.v1.rpcs.entities.pagevisit.Request"}.get(path.split("?")[0][4:])
            if name:
                try:
                    log(json.dumps(app.schema.decode(name, body), default=jsonable)[:4000])
                except Exception as e:
                    log("decode failed: %r  %s" % (e, body[:200].hex()))
        if path.startswith("/v1/") and body:
            kind = path.split("?")[0][4:]
            fn = getattr(app, "rpc_" + kind.replace("-", "_"), None)
            if fn:
                try:
                    resp = fn(app.schema.decode(app.request_types[kind], body))
                except Exception as e:
                    import traceback
                    log("handler failed: " + traceback.format_exc())
                    return self.reply(500)
                data = app.schema.encode(app.response_types[kind], resp)
                log("-> " + json.dumps(resp, default=jsonable)[:3000])
                return self.reply(200, data, "application/x-protobuf")
        if path.startswith("/stream/"):
            # what a TrackSourceEntity points at: pick the best current stream of the station and redirect to it
            urls = app.tunein.streams(urllib.parse.unquote(path[8:].split("?")[0]))
            if not urls:
                return self.reply(404)
            log("stream -> %s" % urls[0])
            self.send_response(302)
            self.send_header("Location", urls[0])
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if path.startswith("/icon/"):
            # the source menu's icon (Api.icon): the image's own launcher icon, read from the rootfs
            name = path[6:].split("?")[0]
            icon = ICONS.get(name)
            if icon and app.rootfs:
                for theme in ("night", "day"):
                    try:
                        with open(os.path.join(app.rootfs, "usr/tesla/UI/assets", theme, icon), "rb") as f:
                            return self.reply(200, f.read(), "image/png")
                    except OSError:
                        pass
            return self.reply(404)
        # Controls > Upgrades: QtCar asks mothership for a payment page URL (POST /vehicles/<VIN>/payment_url,
        # {"flow":"upgrades"}) and loads JSON from it; empty lists show "No available upgrades or subscriptions"
        # (it said "Service Unavailable" without an answer)
        if re.match(r"^/vehicles/[^/]*/payment_url", path):
            return self.reply(200, json.dumps({"url": "http://127.0.0.1:%d/upgrades.json" % app.port}).encode(), "application/json")
        if path.startswith("/upgrades.json"):
            return self.reply(200, json.dumps({"upgrades": [], "subscriptions": [], "trials": []}).encode(), "application/json")
        if "/jwt_token" in path:
            return self.reply(200, json.dumps({"token": "stand-in-jwt"}).encode())
        self.reply(404)

    do_GET = do_POST = do_PUT = handle_any


# /icon/NAME -> the image's own icon file (under usr/tesla/UI/assets/<night|day>/)
ICONS = {"tunein.png": "app/launcher/icon_tunein.png"}

class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def carve_from(rootfs, desc):
    """Descriptors of the rootfs' media library into DESC (skipped while the library is the same)."""
    lib = os.path.join(rootfs, "usr/tesla/UI/lib/libQtCarMediaV2.so.1.0.0")
    with open(lib, "rb") as f:
        data = f.read()
    stamp = hashlib.sha256(data).hexdigest()
    mark = os.path.join(desc, ".source")
    if os.path.exists(mark) and open(mark).read().strip() == stamp:
        return
    blobs = pbschema.carve(data)
    if not blobs:
        sys.exit("no protobuf descriptors in %s" % lib)
    for fn in os.listdir(desc) if os.path.isdir(desc) else []:
        if fn.endswith(".pb"):
            os.remove(os.path.join(desc, fn))
    pbschema.save_carved(blobs, desc)
    with open(mark, "w") as f:
        f.write(stamp + "\n")
    log("carved %d descriptors from %s" % (len(blobs), lib))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=4567)
    ap.add_argument("--desc", default=os.path.join(HERE, "work", "desc"))
    ap.add_argument("--rootfs", help="carve the descriptors from this rootfs' libQtCarMediaV2 (when they changed)")
    a = ap.parse_args()
    if a.rootfs:
        carve_from(a.rootfs, a.desc)
    srv = Server(("127.0.0.1", a.port), Handler)
    schema = pbschema.Schema(pbschema.load_carved(a.desc))
    srv.app = tesla_api.Api(schema, a.port, tunein.TuneIn(os.path.join(HERE, 'work', 'cache')), log)
    srv.app.rootfs = a.rootfs
    log("listening on 127.0.0.1:%d" % a.port)
    srv.serve_forever()


if __name__ == "__main__":
    main()
