#!/usr/bin/env python3
"""Stands in for a phone, for testing without one: sends fixes for a drive in a circle or along a
GPX track to phone-bridge.py, the way the web page and the apps do (docs/phone.md).

  fake-phone.py --circle 37.4419,-122.1430 --radius 150 --speed-kmh 40     round and round
  fake-phone.py --gpx track.gpx --speed-kmh 50                              along a track
  fake-phone.py --target https://192.168.1.20:4455 --fingerprint AB:CD:..   to a bridge on the network
  fake-phone.py --no-tls --target http://127.0.0.1:4455                     a bridge started with --no-tls
  (without --target: this PC's LAN address, where ./tesla start --phone listens by default)

The token comes from --token, $PHONE_TOKEN or the bridge's token file (this user's
~/.config/tesla-mcu/phone/token). A bridge with its self-signed certificate: --insecure, or
--fingerprint (the SHA-256 ./tesla phone prints) to check it, or --cafile cert.pem.
"""
import argparse, hashlib, http.client, json, math, os, random, socket, ssl, sys, time
import urllib.parse
import xml.etree.ElementTree as ET

EARTH_R = 6371008.8


def advance(lat, lon, heading, metres):
    h = math.radians(heading)
    return (lat + math.degrees(metres * math.cos(h) / EARTH_R),
            lon + math.degrees(metres * math.sin(h) / (EARTH_R * math.cos(math.radians(lat)))))


def distance(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * EARTH_R * math.asin(math.sqrt(h))


def bearing(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    y = math.sin(lo2 - lo1) * math.cos(la2)
    x = math.cos(la1) * math.sin(la2) - math.sin(la1) * math.cos(la2) * math.cos(lo2 - lo1)
    return math.degrees(math.atan2(y, x)) % 360


class Circle:
    """Clockwise round a centre; starts north of it, heading east. position(s) for s seconds."""

    def __init__(self, center, radius, speed_ms):
        self.center, self.radius, self.speed = center, radius, speed_ms

    def at(self, s):
        theta = (self.speed * s / self.radius) % (2 * math.pi)       # clockwise from north
        deg = math.degrees(theta)
        lat, lon = advance(self.center[0], self.center[1], deg, self.radius)
        return lat, lon, self.speed, (deg + 90) % 360


class Path:
    """Along points at a speed, back and forth at the end."""

    def __init__(self, points, speed_ms):
        self.points, self.speed = points, speed_ms
        self.legs = [distance(a, b) for a, b in zip(points, points[1:])]
        self.total = sum(self.legs)

    def at(self, s):
        if self.total <= 0:
            return self.points[0][0], self.points[0][1], 0.0, 0.0
        d = (self.speed * s) % (2 * self.total)
        back = d > self.total
        if back:
            d = 2 * self.total - d
        for (a, b), leg in zip(zip(self.points, self.points[1:]), self.legs):
            if d <= leg or leg == self.legs[-1]:
                f = d / leg if leg else 0
                h = bearing(a, b)
                return (a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f, self.speed,
                        (h + 180) % 360 if back else h)
            d -= leg


def gpx_points(path):
    pts = []
    for el in ET.parse(path).getroot().iter():
        if el.tag.split("}")[-1] in ("trkpt", "rtept", "wpt"):
            pts.append((float(el.get("lat")), float(el.get("lon"))))
    if len(pts) < 2:
        sys.exit("%s: no track points" % path)
    return pts


def make_fix(track, s, args, rng, seq):
    """The fix at s seconds into the drive (before --still: standing at the start)."""
    moving = s >= args.still
    lat, lon, speed, heading = track.at(max(0.0, s - args.still))
    if not moving:
        speed = 0.0
    if args.jitter:
        lat, lon = advance(lat, lon, rng.uniform(0, 360), abs(rng.gauss(0, args.jitter)))
        speed = max(0.0, speed + rng.gauss(0, 0.3)) if moving else 0.0
    fix = {"v": 1, "t": int(time.time() * 1000), "lat": round(lat, 7), "lon": round(lon, 7), "alt": args.alt,
           "acc": args.accuracy, "src": "fake", "dev": args.dev, "seq": seq}
    if not args.no_speed:
        fix["speed"] = round(speed, 2)
    if not args.no_bearing and moving:
        fix["bearing"] = round(heading, 1)
    if args.battery is not None:
        fix["bat"] = args.battery
        fix["charging"] = False
    return fix


class Client:
    """One keep-alive connection to the bridge; checks the certificate by fingerprint if asked."""

    def __init__(self, url, token, fingerprint=None, cafile=None, insecure=False):
        u = urllib.parse.urlsplit(url)
        self.tls = u.scheme == "https"
        self.host, self.port = u.hostname, u.port or (443 if self.tls else 80)
        self.token = token
        self.fingerprint = fingerprint.replace(":", "").upper() if fingerprint else None
        self.ctx = None
        if self.tls:
            if cafile:
                self.ctx = ssl.create_default_context(cafile=cafile)
                self.ctx.check_hostname = False
            elif fingerprint or insecure:
                self.ctx = ssl.create_default_context()
                self.ctx.check_hostname = False
                self.ctx.verify_mode = ssl.CERT_NONE
            else:
                self.ctx = ssl.create_default_context()
        self.conn = None

    def connect(self):
        if self.tls:
            self.conn = http.client.HTTPSConnection(self.host, self.port, timeout=8, context=self.ctx)
        else:
            self.conn = http.client.HTTPConnection(self.host, self.port, timeout=8)
        self.conn.connect()
        if self.fingerprint:
            got = hashlib.sha256(self.conn.sock.getpeercert(binary_form=True)).hexdigest().upper()
            if got != self.fingerprint:
                self.conn.close()
                self.conn = None
                raise ssl.SSLError("certificate fingerprint %s is not the expected one" % got)

    def request(self, method, path, body=None, token=True):
        """(status, parsed JSON or text). Reconnects once if the kept connection died."""
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = "Bearer " + self.token
        data = json.dumps(body).encode() if body is not None else None
        for attempt in (0, 1):
            try:
                if self.conn is None:
                    self.connect()
                self.conn.request(method, path, body=data, headers=headers)
                r = self.conn.getresponse()
                raw = r.read()
                if r.getheader("Connection", "").lower() == "close":
                    self.conn.close()
                    self.conn = None
                try:
                    return r.status, json.loads(raw)
                except ValueError:
                    return r.status, raw.decode(errors="replace")
            except (OSError, http.client.HTTPException):
                if self.conn:
                    self.conn.close()
                self.conn = None
                if attempt:
                    raise

    def post_fix(self, fix):
        return self.request("POST", "/api/v1/fix", fix)

    def status(self):
        return self.request("GET", "/api/v1/status")


def default_token():
    if os.environ.get("PHONE_TOKEN"):
        return os.environ["PHONE_TOKEN"]
    folder = os.environ.get("PHONE_STATE_DIR") or os.path.join(
        os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "tesla-mcu", "phone")
    try:
        with open(os.path.join(folder, "token")) as f:
            return f.read().strip()
    except OSError:
        return ""


def default_target():
    """Where ./tesla start --phone listens by default: this PC's address on the route to the internet."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 9))
        return "https://%s:4455" % s.getsockname()[0]
    except OSError:
        return "https://127.0.0.1:4455"
    finally:
        s.close()


def parse_point(text):
    lat, lon = text.split(",")
    return float(lat), float(lon)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--target", default=default_target(), metavar="URL",
                    help="the bridge (default: this PC's LAN address, port 4455, as ./tesla start --phone listens)")
    ap.add_argument("--token", help="the pairing token (default: $PHONE_TOKEN or the bridge's token file)")
    ap.add_argument("--fingerprint", metavar="SHA256", help="accept the certificate with this fingerprint")
    ap.add_argument("--cafile", metavar="PEM", help="verify against this certificate (the bridge's cert.pem)")
    ap.add_argument("--insecure", action="store_true", help="don't check the certificate")
    ap.add_argument("--circle", type=parse_point, metavar="LAT,LON", help="drive round this centre (default 37.4419,-122.1430)")
    ap.add_argument("--radius", type=float, default=150.0, help="circle radius in m (default 150)")
    ap.add_argument("--gpx", help="drive along this GPX track, back and forth")
    ap.add_argument("--speed-kmh", type=float, default=40.0, help="speed (default 40)")
    ap.add_argument("--still", type=float, default=0.0, metavar="S", help="stand still this long first")
    ap.add_argument("--rate", type=float, default=1.0, help="fixes per second (default 1)")
    ap.add_argument("--seconds", type=float, default=0, help="stop after this long (default: until Ctrl+C)")
    ap.add_argument("--silence", metavar="FROM:LEN", help="send nothing from second FROM for LEN seconds (a tunnel)")
    ap.add_argument("--no-speed", action="store_true", help="leave out the speed (the bridge works it out)")
    ap.add_argument("--no-bearing", action="store_true", help="leave out the bearing")
    ap.add_argument("--jitter", type=float, default=0.0, metavar="M", help="noise on the position in m")
    ap.add_argument("--accuracy", type=float, default=5.0, help="reported accuracy in m (default 5)")
    ap.add_argument("--alt", type=float, default=30.0)
    ap.add_argument("--battery", type=int, help="battery level to report")
    ap.add_argument("--dev", default="fake-phone", help="device id (default fake-phone)")
    ap.add_argument("--seed", type=int, default=1, help="random seed for --jitter")
    ap.add_argument("-q", "--quiet", action="store_true")
    args = ap.parse_args()

    token = args.token or default_token()
    if not token:
        sys.exit("no token: --token, $PHONE_TOKEN, or start the bridge/./tesla phone once")
    speed = args.speed_kmh / 3.6
    track = Path(gpx_points(args.gpx), speed) if args.gpx else Circle(args.circle or (37.4419, -122.1430), args.radius, speed)
    silence = tuple(map(float, args.silence.split(":"))) if args.silence else None
    client = Client(args.target, token, args.fingerprint, args.cafile, args.insecure)
    rng = random.Random(args.seed)
    start = time.monotonic()
    seq = 0
    try:
        while True:
            s = time.monotonic() - start
            if args.seconds and s > args.seconds:
                return
            if silence and silence[0] <= s < silence[0] + silence[1]:
                time.sleep(0.2)
                continue
            seq += 1
            fix = make_fix(track, s, args, rng, seq)
            try:
                status, answer = client.post_fix(fix)
                if not args.quiet:
                    print("%6.1fs %s %.6f,%.6f -> %s %s" % (s, "still" if s < args.still else "drive", fix["lat"], fix["lon"],
                          status, json.dumps(answer) if isinstance(answer, dict) else answer), flush=True)
                if status == 401:
                    sys.exit("401: the bridge doesn't accept this token")
            except (OSError, http.client.HTTPException) as e:
                print("%6.1fs send failed: %s" % (s, e), file=sys.stderr, flush=True)
            time.sleep(max(0.0, 1.0 / args.rate - ((time.monotonic() - start) - s)))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
