#!/usr/bin/env python3
"""A phone's position and speed -> the Tesla UI: the arrow and the speedometer follow the phone.

The phone (the web page this serves, or an app) POSTs its fixes as JSON over HTTPS; this hands
them on like the BeamNG bridge does:

    phone -> HTTPS :4455 -> this -> tesla-can.py's control port (gear, speed, odometer)
                                 -> NMEA to QtCarGpsManager (:63277)

Protocol, pairing and security: docs/phone.md. Standard library only (the certificate is made
with the openssl command).

  phone-bridge.py                         listen on this PC's LAN address, :4455
  phone-bridge.py --listen 127.0.0.1:4455   only this PC (a cable: adb reverse)
  phone-bridge.py --listen 0.0.0.0:4455     every interface
  phone-bridge.py --pair                  show the pairing link, the token and a QR code
  phone-bridge.py --pair --new-token      make a new token first (phones pair again)
"""
import argparse, collections, hashlib, hmac, http.server, importlib.util, json, math, os, re, secrets
import shutil, socket, socketserver, ssl, subprocess, sys, tempfile, threading, time, urllib.parse

HERE = os.path.dirname(os.path.realpath(__file__))
REPO = os.path.dirname(HERE)
WEB = os.path.join(HERE, "web")
DEFAULT_PORT = 4455
CONTROL = ("127.0.0.1", 20180)      # tesla-can.py
GPS_TARGET = ("127.0.0.1", 63277)   # QtCarGpsManager
SEED = (37.4419, -122.1430)         # where the car stands before the first fix
EARTH_R = 6371008.8

GPS_PERIOD = 0.2            # NMEA, s
LOOP_PERIOD = 0.05          # CAN values, s
MAX_BODY = 16 * 1024
MAX_FIXES = 50
MAX_CONNECTIONS = 16
RATE_LIMIT = 20             # requests per second and client
AUTH_FAILS, AUTH_WINDOW = 8, 60.0
DEAD_RECKONING = 2.5        # s: how long the position is carried on between fixes
MOVING_ABOVE, STILL_BELOW = 1.0, 0.5    # m/s: the car counts as moving (like tesla-gps.py's receiver mode)
HEADING_MIN_MOVE = 5.0      # m: a heading from positions needs this much distance
STATIC = {"/": ("index.html", "text/html; charset=utf-8"), "/index.html": ("index.html", "text/html; charset=utf-8"),
          "/app.js": ("app.js", "text/javascript; charset=utf-8"), "/style.css": ("style.css", "text/css; charset=utf-8")}
DEV_RE = re.compile(r"^[A-Za-z0-9._-]{1,32}$")


def log(msg):
    print("%s %s" % (time.strftime("%H:%M:%S"), msg), file=sys.stderr, flush=True)


# --- state folder: token, key, certificate -----------------------------------------------------

def state_dir(path=None):
    path = path or os.environ.get("PHONE_STATE_DIR") or os.path.join(
        os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "tesla-mcu", "phone")
    os.makedirs(path, mode=0o700, exist_ok=True)
    return path


def write_private(path, data, mode=0o600):
    """Atomically: a half-written key must never be read by a second process."""
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".tmp-")
    try:
        os.fchmod(fd, mode)
        with os.fdopen(fd, "w") as f:
            f.write(data)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def load_token(folder, new=False):
    path = os.path.join(folder, "token")
    if not new and os.path.exists(path):
        with open(path) as f:
            token = f.read().strip()
        if len(token) >= 16:
            return token
    token = secrets.token_urlsafe(16)
    write_private(path, token + "\n")
    return token


def lan_address():
    """This PC's address on the route to the internet (no packet is sent), else loopback."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 9))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def pair_address():
    """The address to put in a pairing link: the route to the internet if there is one, else the
    first private address the PC has (the car's Wi-Fi may not be up yet when ./tesla start prints
    the link), else a placeholder. Never loopback: a phone can't reach that."""
    host = lan_address()
    if host != "127.0.0.1":
        return host
    try:
        out = subprocess.run(["hostname", "-I"], capture_output=True, text=True, timeout=3).stdout.split()
    except (OSError, subprocess.SubprocessError):
        out = []
    private = [a for a in out if re.fullmatch(r"(10|192\.168|172\.(1[6-9]|2\d|3[01]))\.[\d.]+", a)]
    return private[0] if private else "<this-PC's-address>"


def local_addresses():
    """All of this PC's IPv4 addresses (for the certificate's names)."""
    found = {lan_address(), "127.0.0.1"}
    try:
        out = subprocess.run(["hostname", "-I"], capture_output=True, text=True, timeout=3).stdout.split()
        found.update(a for a in out if re.fullmatch(r"\d+\.\d+\.\d+\.\d+", a))
    except (OSError, subprocess.SubprocessError):
        pass
    return sorted(found)


def resolve_listen(text):
    """ADDR:PORT (ADDR auto = this PC's LAN address) as (host, port)."""
    host, _, port = text.rpartition(":")
    if not port.isdigit():
        host, port = text, str(DEFAULT_PORT)
    if host in ("", "auto"):
        host = lan_address()
        if host == "127.0.0.1":     # no route yet (the car's Wi-Fi comes up after ./tesla start): every interface
            host = "0.0.0.0"
    return host, int(port)


def names_for(host):
    """The certificate's subject alternative names for listening on host."""
    ips = set(local_addresses()) if host in ("0.0.0.0", "") else {host, "127.0.0.1"}
    dns = {"localhost"}
    name = socket.gethostname()
    if name:
        dns.update({name, name.split(".")[0] + ".local"})
    return sorted(ips), sorted(dns)


def ensure_cert(folder, host, new=False):
    """key.pem and cert.pem in the folder: the key stays, the certificate is made again when the
    address isn't in it (or new). Returns (cert path, key path, SHA-256 of the certificate)."""
    key, cert, names = (os.path.join(folder, n) for n in ("key.pem", "cert.pem", "names"))
    ips, dns = names_for(host)
    want = ",".join(["IP:" + i for i in ips] + ["DNS:" + d for d in dns])
    have = set()
    if os.path.exists(names):
        with open(names) as f:
            have = set(f.read().strip().split(","))
    ok = os.path.exists(cert) and os.path.exists(key) and not new
    if ok:
        # listening on one address: it has to be in the certificate; on every one: all of them
        ok = set(want.split(",")) <= have if host in ("0.0.0.0", "") else ("IP:" + host) in have
    if not ok:
        if shutil.which("openssl") is None:
            sys.exit("openssl is needed for the certificate (or --no-tls)")
        if new and os.path.exists(key):
            os.unlink(key)
        old = os.umask(0o077)
        try:
            if not os.path.exists(key):
                subprocess.run(["openssl", "ecparam", "-genkey", "-name", "prime256v1", "-noout", "-out", key],
                               check=True, capture_output=True)
            tmp = cert + ".new"
            subprocess.run(["openssl", "req", "-x509", "-new", "-key", key, "-out", tmp, "-days", "825", "-sha256",
                            "-subj", "/CN=Tesla MCU phone bridge", "-addext", "subjectAltName=" + want,
                            "-addext", "extendedKeyUsage=serverAuth", "-addext", "keyUsage=digitalSignature"],
                           check=True, capture_output=True)
            os.chmod(tmp, 0o644)
            os.replace(tmp, cert)
        finally:
            os.umask(old)
        write_private(names, want + "\n", 0o644)
        log("made a certificate for %s" % want.replace("IP:", "").replace("DNS:", ""))
    return cert, key, fingerprint(cert)


def fingerprint(cert_path):
    with open(cert_path) as f:
        der = ssl.PEM_cert_to_DER_cert(f.read())
    h = hashlib.sha256(der).hexdigest().upper()
    return ":".join(h[i:i + 2] for i in range(0, len(h), 2))


# --- fixes ---------------------------------------------------------------------------------------

def number(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def parse_fix(raw):
    """One JSON object as a fix: (dict, None), or (None, why not). Missing optional values are
    left out of the result; unknown fields are ignored."""
    if not isinstance(raw, dict):
        return None, "a fix is a JSON object"
    v = raw.get("v", 1)
    if not number(v) or v > 1:
        return None, "unknown protocol version %r" % (v,)
    lat, lon = raw.get("lat"), raw.get("lon")
    if not number(lat) or not number(lon):
        return None, "lat and lon are required numbers"
    if not -90 <= lat <= 90 or not -180 <= lon <= 180:
        return None, "lat or lon out of range"
    if lat == 0 and lon == 0:
        return None, "0,0 is no position"
    fix = {"lat": float(lat), "lon": float(lon)}
    for key in ("alt", "acc", "vacc", "speed", "bearing", "bat"):
        value = raw.get(key)
        if value is None:
            continue
        if not number(value):
            return None, "%s is not a number" % key
        fix[key] = float(value)
    if "speed" in fix and fix["speed"] < 0:
        del fix["speed"]
    elif "speed" in fix and fix["speed"] > 150:
        return None, "speed over 150 m/s"
    if "bearing" in fix:
        if 0 <= fix["bearing"] < 360:
            pass
        elif fix["bearing"] == 360:
            fix["bearing"] = 0.0
        else:
            del fix["bearing"]
    if "acc" in fix and fix["acc"] < 0:
        del fix["acc"]
    if "bat" in fix:
        fix["bat"] = min(100.0, max(0.0, fix["bat"]))
    t = raw.get("t")
    if t is not None:
        if not number(t) or t < 0:
            return None, "t is not a time in ms"
        fix["t"] = int(t)
    if isinstance(raw.get("charging"), bool):
        fix["charging"] = raw["charging"]
    if isinstance(raw.get("src"), str):
        fix["src"] = raw["src"][:16]
    dev = raw.get("dev")
    if dev is not None:
        if not isinstance(dev, str) or not DEV_RE.match(dev):
            return None, "dev: up to 32 of A-Za-z0-9._-"
        fix["dev"] = dev
    return fix, None


def parse_body(data):
    """The POST body as a list of fixes, or an error text."""
    try:
        body = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None, "not JSON"
    raw = body.get("fixes") if isinstance(body, dict) and "fixes" in body else [body]
    if not isinstance(raw, list) or not raw:
        return None, "fixes must be a list"
    if len(raw) > MAX_FIXES:
        return None, "more than %d fixes" % MAX_FIXES
    fixes = []
    for r in raw:
        fix, why = parse_fix(r)
        if why:
            return None, why
        fixes.append(fix)
    return fixes, None


def distance(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * EARTH_R * math.asin(math.sqrt(h))


def bearing(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    y = math.sin(lo2 - lo1) * math.cos(la2)
    x = math.cos(la1) * math.sin(la2) - math.sin(la1) * math.cos(la2) * math.cos(lo2 - lo1)
    return math.degrees(math.atan2(y, x)) % 360


def advance(lat, lon, heading, metres):
    """A point metres away along heading (degrees from north)."""
    h = math.radians(heading)
    return (lat + math.degrees(metres * math.cos(h) / EARTH_R),
            lon + math.degrees(metres * math.sin(h) / (EARTH_R * math.cos(math.radians(lat)))))


class Tracker:
    """The phone's state: what the last accepted fixes say, as the UI wants it. Thread-safe: the
    HTTP threads put fixes in, the main loop reads."""

    def __init__(self, seed=SEED, stale_after=15.0, max_age=5.0, max_accuracy=100.0, clock=time.time):
        self.lock = threading.Lock()
        self.stale_after, self.max_age, self.max_accuracy = stale_after, max_age, max_accuracy
        self.clock = clock
        self.lat, self.lon, self.alt, self.heading = seed[0], seed[1], 30.0, 0.0
        self.speed, self.moving = 0.0, False
        self.seen = None            # monotonic time of the last accepted fix
        self.last_t = None          # its t
        self.offsets = collections.deque(maxlen=60)
        self.source, self.source_seen = None, -1e9
        self.ref = None             # (lat, lon, t ms or None, monotonic) the speed is derived from
        self.ref_acc = 0.0          # the accuracy (m) of the fix the speed is derived from
        self.derived = 0.0
        self.anchor = None          # where the heading was last taken from
        self.battery = self.charging = None
        self.count, self.rejected = 0, collections.Counter()
        self.lost = False

    def ingest(self, fix, remote, now):
        """A parsed fix at monotonic time now. (used, reason)."""
        with self.lock:
            who = fix.get("dev") or remote
            if self.source not in (None, who) and now - self.source_seen < self.stale_after:
                return self.reject("another phone is active")
            if "acc" in fix and fix["acc"] > self.max_accuracy:
                return self.reject("accuracy %.0f m" % fix["acc"])
            if self.source != who:
                log("phone: %s (%s)" % (who, fix.get("src", "?")))
                self.source, self.ref, self.anchor, self.last_t, self.derived = who, None, None, None, 0.0
                self.offsets.clear()
            if "t" in fix:
                offset = self.clock() * 1000 - fix["t"]
                if self.last_t is not None and fix["t"] <= self.last_t:
                    if self.last_t - fix["t"] > 5000:
                        self.offsets.clear()        # the phone's clock was set: start over
                    else:
                        return self.reject("old fix")
                self.offsets.append(offset)
                if offset - min(self.offsets) > self.max_age * 1000:
                    return self.reject("stale")
            pos = (fix["lat"], fix["lon"])
            speed = fix.get("speed")
            if speed is None:
                speed = self.derive_speed(fix, pos, now)
            else:
                self.ref, self.derived = None, 0.0
            self.moving = speed > (STILL_BELOW if self.moving else MOVING_ABOVE)
            self.speed = speed if self.moving else 0.0
            if not self.moving:
                self.anchor = pos
            elif "bearing" in fix:
                self.heading, self.anchor = fix["bearing"], pos
            elif self.anchor is None:
                self.anchor = pos
            elif distance(self.anchor, pos) >= HEADING_MIN_MOVE:
                self.heading, self.anchor = bearing(self.anchor, pos), pos
            self.lat, self.lon = pos
            if "alt" in fix:
                self.alt = fix["alt"]
            if "bat" in fix:
                self.battery = fix["bat"]
            self.charging = fix.get("charging", self.charging)
            if "t" in fix:
                self.last_t = fix["t"]
            self.source_seen = self.seen = now
            self.count += 1
            if self.lost:
                self.lost = False
                log("phone is back")
            return True, None

    def derive_speed(self, fix, pos, now):
        """The speed from positions when the phone gave none: over at least half a second, and
        held between (a phone sending 10 fixes a second would show only noise otherwise)."""
        t = fix.get("t")
        acc = float(fix.get("acc") or 0.0)
        if self.ref is None:
            self.ref = (pos[0], pos[1], t, now)
            self.ref_acc = acc
            return 0.0
        dt = (t - self.ref[2]) / 1000 if t is not None and self.ref[2] is not None else now - self.ref[3]
        if dt < 0.5:
            return self.derived
        d = distance(self.ref[:2], pos)
        if d > acc + self.ref_acc:
            # beyond both accuracy circles: real movement (full distance, not the excess)
            self.derived = d / dt if dt <= 10 else 0.0
        else:
            # inside the accuracy circles: a phone indoors jumps around in them (tens of metres every
            # few seconds), and that is not movement, or the car flips P/D at rest. Within 3 s the
            # last speed is held (a car at 3.3 m/s or more leaves the circles by then); after that
            # it stands. The reference stays, so slow real movement still adds up; let go after 20 s.
            if dt < 3:
                return self.derived
            self.derived = 0.0
            if dt < 20:
                return self.derived
        self.ref = (pos[0], pos[1], t, now)
        self.ref_acc = acc
        return self.derived

    def reject(self, reason):
        self.rejected[reason.split(" ")[0]] += 1
        return False, reason

    def snapshot(self, now):
        """(lat, lon, alt, heading, speed m/s, moving, connected) for now: a stale phone stands
        still, a live one's position is carried on a little between fixes."""
        with self.lock:
            if self.seen is None:
                return {"lat": self.lat, "lon": self.lon, "alt": self.alt, "heading": self.heading,
                        "speed": 0.0, "moving": False, "connected": False, "ever": False,
                        "age": None, "battery": None}
            age = now - self.seen
            connected = age <= self.stale_after
            lat, lon, speed, moving = self.lat, self.lon, self.speed, self.moving
            if not connected:
                speed, moving = 0.0, False
            elif moving:
                lat, lon = advance(lat, lon, self.heading, speed * min(age, DEAD_RECKONING))
            return {"lat": lat, "lon": lon, "alt": self.alt, "heading": self.heading, "speed": speed,
                    "moving": moving, "connected": connected, "ever": True, "age": age,
                    "battery": self.battery}

    def stats(self):
        with self.lock:
            return {"fixes": self.count, "rejected": dict(self.rejected)}


# --- HTTP -------------------------------------------------------------------------------------------

class Limiter:
    """Per client: wrong tokens (a lockout) and requests per second."""

    def __init__(self, per_second=RATE_LIMIT):
        self.lock = threading.Lock()
        self.fails = collections.defaultdict(list)
        self.hits = collections.defaultdict(collections.deque)
        self.per_second = per_second

    def locked(self, who, now):
        with self.lock:
            self.fails[who] = [t for t in self.fails[who] if now - t < AUTH_WINDOW]
            return len(self.fails[who]) >= AUTH_FAILS

    def fail(self, who, now):
        with self.lock:
            self.fails[who].append(now)
            return len(self.fails[who])

    def rate(self, who, now):
        with self.lock:
            q = self.hits[who]
            while q and now - q[0] > 1.0:
                q.popleft()
            if len(q) >= self.per_second:
                return False
            q.append(now)
            return True


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 15
    server_version = "tesla-phone"
    sys_version = ""

    def log_message(self, fmt, *args):
        pass

    def reply(self, code, body, ctype="application/json", extra=()):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'")
        for k, v in extra:
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def error(self, code, text, extra=()):
        self.reply(code, {"ok": False, "error": text}, extra=extra)

    def authorized(self):
        """True when the bearer token is right; else the answer is sent."""
        srv, who, now = self.server, self.client_address[0], time.monotonic()
        if srv.limiter.locked(who, now):
            self.error(429, "too many wrong tokens, wait a minute", [("Retry-After", str(int(AUTH_WINDOW)))])
            return False
        auth = self.headers.get("Authorization", "")
        given = auth[7:].strip() if auth[:7].lower() == "bearer " else ""
        if not hmac.compare_digest(given.encode(), srv.token.encode()):
            n = srv.limiter.fail(who, now)
            if n == 1 or n % 20 == 0:
                log("wrong or missing token from %s (%d)" % (who, n))
            self.error(401, "wrong or missing token")
            return False
        if not srv.limiter.rate(who, now):
            self.error(429, "too many requests", [("Retry-After", "1")])
            return False
        return True

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        path = urllib.parse.urlsplit(self.path).path
        if path in STATIC:
            name, ctype = STATIC[path]
            try:
                with open(os.path.join(WEB, name), "rb") as f:
                    return self.reply(200, f.read(), ctype)
            except OSError:
                return self.error(404, "not found")
        if path == "/favicon.ico":
            return self.reply(204, b"", "image/x-icon")
        if path == "/cert.pem" and self.server.cert:
            with open(self.server.cert, "rb") as f:
                return self.reply(200, f.read(), "application/x-pem-file",
                                  [("Content-Disposition", 'attachment; filename="tesla-phone-bridge.pem"')])
        if path == "/api/v1/status":
            if not self.authorized():
                return
            snap = self.server.tracker.snapshot(time.monotonic())
            self.reply(200, dict(ok=True, car=self.server.car(), connected=snap["connected"],
                                 last_fix_age_ms=None if snap["age"] is None else int(snap["age"] * 1000),
                                 lat=snap["lat"], lon=snap["lon"], speed_kmh=round(snap["speed"] * 3.6, 1),
                                 heading=round(snap["heading"]), **self.server.tracker.stats()))
            return
        self.error(404, "not found")

    def do_POST(self):
        path = urllib.parse.urlsplit(self.path).path
        if path != "/api/v1/fix":
            self.close_connection = True
            return self.error(404, "not found")
        if not self.authorized():
            self.close_connection = True      # the body, if any, stays unread
            return
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            self.close_connection = True
            return self.error(400, "Content-Length needed")
        if length < 0 or length > MAX_BODY:
            self.close_connection = True
            return self.error(413, "more than %d bytes" % MAX_BODY)
        fixes, why = parse_body(self.rfile.read(length))
        if why:
            return self.error(400, why)
        srv, now = self.server, time.monotonic()
        used, reason = False, None
        for fix in fixes:
            u, r = srv.tracker.ingest(fix, self.client_address[0], now)
            used, reason = used or u, r if not u else reason
        # a batch counts as used when any fix of it was; the reason is the last one's
        snap = srv.tracker.snapshot(now)
        out = {"ok": True, "used": used, "server_time": int(time.time() * 1000), "car": srv.car(),
               "speed_ui": srv.ui_speed(snap["speed"]), "units": srv.units(),
               "fix_age_ms": None if snap["age"] is None else int(snap["age"] * 1000)}
        if not used:
            out["reason"] = reason
        self.reply(200, out)


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 16

    def __init__(self, addr, tracker, token, ssl_context=None, cert=None, car=lambda: "?", units=lambda: "km/h",
                 ui_speed=lambda ms: round(ms * 3.6), rate=RATE_LIMIT):
        self.tracker, self.token, self.ssl_context, self.cert = tracker, token, ssl_context, cert
        self.car, self.units, self.ui_speed = car, units, ui_speed
        self.limiter = Limiter(rate)
        self.slots = threading.BoundedSemaphore(MAX_CONNECTIONS)
        super().__init__(addr, Handler)

    def get_request(self):
        sock, addr = super().get_request()
        if self.ssl_context:
            sock = self.ssl_context.wrap_socket(sock, server_side=True, do_handshake_on_connect=False)
        return sock, addr

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        super().process_request(request, client_address)

    def finish_request(self, request, client_address):
        try:
            if self.ssl_context:
                request.settimeout(10)
                request.do_handshake()      # in the connection's own thread: a stalled client blocks no one
            super().finish_request(request, client_address)
        except (ssl.SSLError, OSError):
            pass        # a browser turning back at the certificate warning, a port scan
        finally:
            self.slots.release()

    def handle_error(self, request, client_address):
        pass


def tls_context(cert, key):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(cert, key)
    return ctx


# --- towards the UI ----------------------------------------------------------------------------------

def load_module(name, rel):
    spec = importlib.util.spec_from_file_location(name, os.path.join(REPO, rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def ask_car(control, addr, wait=True):
    """Which car tesla-can.py plays; waits for it (./tesla start runs it first)."""
    said = False
    control.settimeout(1.0)
    while True:
        control.sendto(json.dumps({"cmd": "info"}).encode(), addr)
        try:
            return json.loads(control.recv(65536)).get("car")
        except (OSError, ValueError):
            if not said:
                log("waiting for tesla-can.py on :%d" % addr[1])
                said = True


def parse_addr(text):
    host, _, port = text.rpartition(":")
    return host or "127.0.0.1", int(port)


def pair_info(args):
    """The pairing link, the token, the fingerprint: printed by --pair, and the QR code."""
    folder = state_dir(args.state_dir)
    token = load_token(folder, args.new_token)
    bind, port = resolve_listen(args.listen)
    host = pair_address() if bind == "0.0.0.0" else bind
    scheme = "http" if args.no_tls else "https"
    link = "%s://%s:%d/#t=%s" % (scheme, host, port, token)
    print("Web page on the phone (accept the certificate once, then Start):")
    print("  %s" % link)
    if not args.no_tls:
        _, _, fp = ensure_cert(folder, bind, args.new_cert)
        print("Certificate SHA-256 (the page and the apps can be checked against it):")
        print("  %s" % fp)
        app = "teslaphone://pair?host=%s&port=%d&token=%s&fp=%s" % (host, port, token, fp.replace(":", ""))
    else:
        app = "teslaphone://pair?host=%s&port=%d&token=%s&tls=0" % (host, port, token)
    print("Apps (host, port, token; or paste this):")
    print("  %s" % app)
    print("Token: %s" % token)
    qr = shutil.which("qrencode")
    if qr:
        print()
        subprocess.run([qr, "-t", "ANSIUTF8", "-m", "1", link])
    else:
        try:
            import qrcode
            q = qrcode.QRCode(border=1)
            q.add_data(link)
            q.print_ascii(invert=True)
        except ImportError:
            print("(no QR code: install qrencode, e.g. sudo dnf install qrencode)")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--listen", default="auto:%d" % DEFAULT_PORT, metavar="ADDR:PORT",
                    help="where the phone connects (default auto:%d: this PC's LAN address; 0.0.0.0 = every interface)" % DEFAULT_PORT)
    ap.add_argument("--no-tls", action="store_true", help="plain HTTP (tests, a cable); a browser then gives its position only to localhost")
    ap.add_argument("--state-dir", help="token, key and certificate (default ~/.config/tesla-mcu/phone, or PHONE_STATE_DIR)")
    ap.add_argument("--pair", action="store_true", help="print the pairing link, the token and a QR code, and exit")
    ap.add_argument("--new-token", action="store_true", help="make a new token (every phone has to pair again)")
    ap.add_argument("--new-cert", action="store_true", help="make a new key and certificate")
    ap.add_argument("--print-address", action="store_true", help="print the address --listen resolves to, and exit")
    ap.add_argument("--seed", type=lambda s: tuple(map(float, s.split(","))), default=SEED, metavar="LAT,LON",
                    help="where the car stands before the first fix (default %s,%s)" % SEED)
    ap.add_argument("--max-accuracy", type=float, default=100.0, metavar="M", help="don't use fixes less accurate than this (default 100)")
    ap.add_argument("--stale-after", type=float, default=15.0, metavar="S", help="s without a fix: the phone is lost, the car stops (default 15: a phone indoors sends one every 5-10 s)")
    ap.add_argument("--max-age", type=float, default=5.0, metavar="S", help="fixes older than this on arrival aren't used (default 5)")
    ap.add_argument("--units", choices=("auto", "kmh", "mph"), default="auto", help="the speed's unit (default auto: the UI's setting)")
    ap.add_argument("--battery", action="store_true", help="the phone's battery level as the car's")
    ap.add_argument("--odometer", type=float, default=12345, help="start odometer in km (default 12345)")
    ap.add_argument("--no-gps", action="store_true", help="no position for QtCar (speed only)")
    ap.add_argument("--no-can", action="store_true", help="no vehicle data (tesla-can.py isn't running): position only")
    ap.add_argument("--car", choices=("Model 3", "Model S/X"), default="Model 3", help="with --no-can: which firmware")
    ap.add_argument("--control", type=parse_addr, default=CONTROL, metavar="ADDR:PORT", help="tesla-can.py's control port (default 127.0.0.1:20180)")
    ap.add_argument("--gps-target", type=parse_addr, default=GPS_TARGET, metavar="ADDR:PORT", help="GpsManager's NMEA port (default 127.0.0.1:63277)")
    ap.add_argument("--qtcar-port", type=int, default=4220, help="QtCar's data value port, to read the UI's unit (0: don't)")
    ap.add_argument("--no-keeper", action="store_true", help="don't keep GpsManager's raw position flag (tests)")
    args = ap.parse_args()

    if args.print_address:
        host = resolve_listen(args.listen)[0]
        print(pair_address() if host == "0.0.0.0" else host)
        return
    if args.pair:
        pair_info(args)
        return

    folder = state_dir(args.state_dir)
    token = load_token(folder, args.new_token)
    host, port = resolve_listen(args.listen)
    cert = ctx = None
    fp = ""
    if not args.no_tls:
        cert, key, fp = ensure_cert(folder, host, args.new_cert)
        ctx = tls_context(cert, key)

    beamng = load_module("beamng_bridge", "beamng/beamng-bridge.py")
    beamng.GONE_AFTER = float("inf")        # staleness is the tracker's: the car parks, the bridge stays
    control = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    car = args.car
    if not args.no_can:
        car = ask_car(control, args.control)
        if car not in beamng.MAPS:
            sys.exit("tesla-can.py plays %r, no signals for it here" % car)
        control.setblocking(False)
    log("car: %s" % car)

    def send(values):
        control.sendto(json.dumps({"cmd": "set", "values": values, "source": "phone", "quiet": True}).encode(), args.control)
        try:
            while True:
                reply = json.loads(control.recv(65536))
                if reply.get("error"):
                    log("tesla-can.py: %s" % reply["error"])
        except (OSError, ValueError):
            pass

    bridge = beamng.Bridge(send, beamng.MAPS[car], args.odometer)
    if args.units != "auto":
        bridge.metric = args.units == "kmh"
    elif (args.qtcar_port or os.environ.get("TESLA_QTCAR_DB")) and not args.no_can:
        beamng.QTCAR_PORT = args.qtcar_port
        threading.Thread(target=beamng.watch_units, args=(bridge,), daemon=True).start()

    tracker = Tracker(args.seed, args.stale_after, args.max_age, args.max_accuracy)
    server = Server((host, port), tracker, token, ctx, cert, car=lambda: car,
                    units=lambda: "km/h" if bridge.metric else "mph",
                    ui_speed=lambda ms: round(ms * 3.6 if bridge.metric else ms * 2.236936))
    gps = None
    if not args.no_gps:
        tesla_gps = load_module("tesla_gps", "vehicle/tesla-gps.py")
        if not args.no_keeper:
            tesla_gps.RawGpsKeeper((4160,) if car == "Model S/X" else tesla_gps.RawGpsKeeper.PORTS).start()
        gps = (socket.socket(socket.AF_INET, socket.SOCK_DGRAM), tesla_gps.nmea_sentences)

    threading.Thread(target=server.serve_forever, daemon=True).start()
    log("listening on %s://%s:%d  (pairing link and QR code: ./tesla phone)" % ("http" if args.no_tls else "https", host, port))
    if fp:
        log("certificate SHA-256 %s" % fp)
    if host == "0.0.0.0":
        log("listening on every interface")
    last_gps, last, connected = 0.0, time.monotonic(), None
    try:
        while True:
            time.sleep(LOOP_PERIOD)
            now = time.monotonic()
            snap = tracker.snapshot(now)
            if snap["ever"] and snap["connected"] != connected:
                connected = snap["connected"]
                log("phone connected" if connected else "no fix for %g s: the phone is lost, the car stops" % args.stale_after)
            if gps and now - last_gps >= GPS_PERIOD:
                last_gps = now
                gps[0].sendto(gps[1](snap["lat"], snap["lon"], snap["speed"], snap["heading"], snap["alt"]).encode(), args.gps_target)
            if snap["ever"] and not args.no_can:
                bridge.connected = True
                bridge.sender_seen = now
                bridge.odometer({"speed": snap["speed"]}, min(now - last, 1.0))
                state = dict(speed=snap["speed"], gear="D" if snap["moving"] else "P", ignition=2)
                if args.battery and snap["battery"] is not None:
                    state["fuel"] = snap["battery"] / 100
                bridge.state.update(state)
                bridge.tick(now)
            last = now
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
