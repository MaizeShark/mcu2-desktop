#!/usr/bin/env python3
"""Tests of the phone bridge without a phone and without the car: fixes, the tracker, the
HTTPS server (token, limits), and a drive from fake-phone.py through the real bridge process to a
fake tesla-can.py (control port) and an NMEA sink. Own ports on 127.0.0.1 only; no sudo.

    python3 phone/test_bridge.py
"""
import importlib.util, json, os, queue, shutil, socket, subprocess, sys, tempfile, threading, time, unittest

HERE = os.path.dirname(os.path.realpath(__file__))
REPO = os.path.dirname(HERE)


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, os.path.join(REPO, path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


bridge = load("phone_bridge", "phone/phone-bridge.py")
fake = load("fake_phone", "phone/fake-phone.py")
HAVE_OPENSSL = shutil.which("openssl") is not None


def read_bytes(path):
    with open(path, "rb") as f:
        return f.read()


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class Clock:
    """A settable clock for Tracker(clock=...)."""

    def __init__(self, t=1_700_000_000.0):
        self.t = t

    def __call__(self):
        return self.t


class Fixes(unittest.TestCase):
    def ok(self, raw):
        fix, why = bridge.parse_fix(raw)
        self.assertIsNone(why, raw)
        return fix

    def bad(self, raw):
        fix, why = bridge.parse_fix(raw)
        self.assertIsNone(fix, raw)
        self.assertTrue(why)

    def test_minimal_and_full(self):
        self.assertEqual(self.ok({"lat": 48.1, "lon": 11.5}), {"lat": 48.1, "lon": 11.5})
        f = self.ok({"v": 1, "t": 1700000000123, "lat": 48.1, "lon": -11.5, "alt": 520, "acc": 4.5, "vacc": 8,
                     "speed": 13.9, "bearing": 359.5, "bat": 120, "charging": True, "src": "android",
                     "dev": "a-b_c.1", "seq": 3, "future": "ignored"})
        self.assertEqual((f["speed"], f["bearing"], f["bat"], f["t"], f["dev"]), (13.9, 359.5, 100.0, 1700000000123, "a-b_c.1"))
        self.assertNotIn("future", f)

    def test_unknown_values_dropped(self):
        f = self.ok({"lat": 1, "lon": 2, "speed": -1, "bearing": -1, "acc": -1, "alt": None})
        self.assertEqual(f, {"lat": 1.0, "lon": 2.0})
        self.assertEqual(self.ok({"lat": 1, "lon": 2, "bearing": 360})["bearing"], 0.0)

    def test_refused(self):
        for raw in ({}, {"lat": 1}, {"lat": "1", "lon": 2}, {"lat": True, "lon": 2}, {"lat": 91, "lon": 0},
                    {"lat": 0, "lon": 181}, {"lat": 0, "lon": 0}, {"lat": float("nan"), "lon": 1},
                    {"lat": 1, "lon": 2, "speed": "fast"}, {"lat": 1, "lon": 2, "speed": 900},
                    {"lat": 1, "lon": 2, "v": 2}, {"lat": 1, "lon": 2, "dev": "a b"}, {"lat": 1, "lon": 2, "dev": "x" * 33},
                    {"lat": 1, "lon": 2, "t": "now"}, [], "x", None):
            self.bad(raw)

    def test_body(self):
        fixes, why = bridge.parse_body(json.dumps({"fixes": [{"lat": 1, "lon": 2}, {"lat": 3, "lon": 4}]}).encode())
        self.assertEqual((len(fixes), why), (2, None))
        self.assertEqual(bridge.parse_body(b"{")[1], "not JSON")
        self.assertIsNotNone(bridge.parse_body(json.dumps({"fixes": []}).encode())[1])
        self.assertIsNotNone(bridge.parse_body(json.dumps({"fixes": [{"lat": 1, "lon": 2}] * 51}).encode())[1])
        self.assertIsNotNone(bridge.parse_body(json.dumps({"fixes": [{"lat": 1}]}).encode())[1])


def load_beamng():
    spec = importlib.util.spec_from_file_location("beamng_bridge", os.path.join(HERE, "..", "beamng", "beamng-bridge.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


beam = load_beamng()


class UnitsFromTheDatabase(unittest.TestCase):
    """The 2023 Model 3's QtCar has no data value server on :4220: the UI's unit comes from its settings database."""

    def db(self, value):
        import sqlite3
        path = os.path.join(tempfile.mkdtemp(), "QtCarSettings.db")
        c = sqlite3.connect(path)
        c.execute("create table data (key text primary key, value blob)")
        if value is not None:
            c.execute("insert into data values ('DataValues/GUI_distanceUnits', ?)",
                      (b"\x00\x00\x00\x02\x00" + value.to_bytes(4, "big"),))
        c.commit(); c.close()
        return path

    def test_kilometers_and_miles(self):
        self.assertIs(beam.db_metric(self.db(1)), True)
        self.assertIs(beam.db_metric(self.db(0)), False)

    def test_unreadable_is_unknown(self):
        self.assertIsNone(beam.db_metric(self.db(None)))
        self.assertIsNone(beam.db_metric("/nonexistent/QtCarSettings.db"))


class Tracking(unittest.TestCase):
    def tracker(self, **kw):
        self.clock = Clock()
        return bridge.Tracker(clock=self.clock, **kw)

    def feed(self, tr, now, lat, lon, **kw):
        fix = {"lat": lat, "lon": lon, "t": int(self.clock() * 1000)}
        fix.update(kw)
        return tr.ingest(fix, "10.0.0.5", now)

    def test_speed_and_heading_as_given(self):
        tr = self.tracker()
        self.assertEqual(self.feed(tr, 100.0, 48.0, 11.0, speed=12.0, bearing=90.0), (True, None))
        s = tr.snapshot(100.0)
        self.assertEqual((s["moving"], s["speed"], s["heading"], s["connected"]), (True, 12.0, 90.0, True))

    def test_derived_speed_and_heading(self):
        tr = self.tracker()
        lat, lon = 48.0, 11.0
        for i in range(8):      # 10 m/s east, one fix a second, no speed and no bearing given
            self.clock.t += 1
            self.feed(tr, 100.0 + i, lat, lon)
            lat, lon = bridge.advance(lat, lon, 90.0, 10.0)
        s = tr.snapshot(107.0)
        self.assertAlmostEqual(s["speed"], 10.0, delta=0.5)
        self.assertAlmostEqual(s["heading"], 90.0, delta=2)

    def test_still_has_no_speed_and_keeps_heading(self):
        tr = self.tracker()
        self.feed(tr, 100.0, 48.0, 11.0, speed=10.0, bearing=200.0)
        self.clock.t += 1
        self.feed(tr, 101.0, 48.0, 11.0, speed=0.3, bearing=12.0)      # GPS noise while standing
        s = tr.snapshot(101.0)
        self.assertEqual((s["moving"], s["speed"], s["heading"]), (False, 0.0, 200.0))

    def test_hysteresis(self):
        tr = self.tracker()
        for now, speed, moving in ((100, 0.8, False), (101, 1.2, True), (102, 0.7, True), (103, 0.4, False)):
            self.clock.t += 1
            self.feed(tr, float(now), 48.0, 11.0, speed=speed)
            self.assertEqual(tr.snapshot(float(now))["moving"], moving, speed)

    def test_dead_reckoning_between_fixes(self):
        tr = self.tracker()
        self.feed(tr, 100.0, 48.0, 11.0, speed=20.0, bearing=0.0)       # north
        a, b = tr.snapshot(100.0), tr.snapshot(101.0)
        self.assertAlmostEqual(bridge.distance((a["lat"], a["lon"]), (b["lat"], b["lon"])), 20.0, delta=0.5)
        self.assertGreater(b["lat"], a["lat"])
        c = tr.snapshot(103.0)      # capped at 2.5 s
        self.assertAlmostEqual(bridge.distance((a["lat"], a["lon"]), (c["lat"], c["lon"])), 50.0, delta=0.5)

    def test_lost_phone_stops_the_car(self):
        tr = self.tracker(stale_after=5.0)
        self.feed(tr, 100.0, 48.0, 11.0, speed=20.0, bearing=0.0)
        s = tr.snapshot(105.5)
        self.assertEqual((s["connected"], s["speed"], s["moving"]), (False, 0.0, False))
        self.assertEqual((s["lat"], s["lon"]), (48.0, 11.0))       # stays where the last fix was
        self.clock.t += 7
        self.assertEqual(self.feed(tr, 107.0, 48.001, 11.0, speed=10.0)[0], True)       # takes over again
        self.assertTrue(tr.snapshot(107.0)["connected"])

    def test_never_heard(self):
        s = bridge.Tracker(seed=(1.5, 2.5)).snapshot(10.0)
        self.assertEqual((s["lat"], s["lon"], s["ever"], s["connected"]), (1.5, 2.5, False, False))

    def test_accuracy(self):
        tr = self.tracker(max_accuracy=50.0)
        ok, why = self.feed(tr, 100.0, 48.0, 11.0, acc=250.0)
        self.assertFalse(ok)
        self.assertIn("accuracy", why)
        self.assertFalse(tr.snapshot(100.0)["ever"])
        self.assertTrue(self.feed(tr, 101.0, 48.0, 11.0, acc=20.0)[0])

    def test_old_and_stale_fixes(self):
        tr = self.tracker()
        base = int(self.clock() * 1000)
        self.assertTrue(tr.ingest({"lat": 48.0, "lon": 11.0, "t": base}, "a", 100.0)[0])
        self.assertEqual(tr.ingest({"lat": 48.0, "lon": 11.0, "t": base - 1000}, "a", 100.1), (False, "old fix"))
        self.clock.t += 20      # arrives 20 s after its time, the clock offset was ~0: stale
        self.assertEqual(tr.ingest({"lat": 48.0, "lon": 11.0, "t": base + 1000}, "a", 120.0), (False, "stale"))
        # the phone's clock set back a minute: the order starts over
        tr2 = self.tracker()
        base = int(self.clock() * 1000)
        tr2.ingest({"lat": 48.0, "lon": 11.0, "t": base}, "a", 100.0)
        self.clock.t -= 60
        self.assertTrue(tr2.ingest({"lat": 48.0, "lon": 11.0, "t": int(self.clock() * 1000)}, "a", 101.0)[0])

    def test_clock_offset_is_learned(self):
        tr = self.tracker()
        # the phone's clock runs 3 minutes ahead: still fine, only the differences count
        for i in range(5):
            self.clock.t += 1
            self.assertTrue(tr.ingest({"lat": 48.0, "lon": 11.0, "t": int((self.clock() + 180) * 1000)}, "a", 100.0 + i)[0])

    def test_indoor_jitter_is_not_movement(self):
        """A phone indoors: a fix every 8 s that jumps around inside its 30 m accuracy circle. The car
        stays parked and the phone isn't lost between fixes (stale after 15 s)."""
        tr = self.tracker()
        jitter = [(0.0, 0.0), (0.00015, 0.0001), (-0.0001, 0.00012), (0.0001, -0.00015), (-0.00012, -0.0001)]
        for i, (dlat, dlon) in enumerate(jitter * 3):
            self.clock.t += 8
            ok, why = tr.ingest({"lat": 48.0 + dlat, "lon": 11.0 + dlon, "acc": 30.0,
                                 "t": int(self.clock() * 1000)}, "a", 100.0 + 8 * i)
            self.assertTrue(ok, why)
            snap = tr.snapshot(100.0 + 8 * i)
            self.assertFalse(snap["moving"], "fix %d" % i)
            self.assertEqual(snap["speed"], 0.0)
            self.assertTrue(snap["connected"])
        self.assertTrue(tr.snapshot(100.0 + 8 * 14 + 10)["connected"])
        self.assertFalse(tr.snapshot(100.0 + 8 * 14 + 16)["connected"])

    def test_another_phone(self):
        tr = self.tracker(stale_after=5.0)
        self.assertTrue(tr.ingest({"lat": 48.0, "lon": 11.0, "dev": "one"}, "a", 100.0)[0])
        self.assertEqual(tr.ingest({"lat": 50.0, "lon": 11.0, "dev": "two"}, "b", 101.0), (False, "another phone is active"))
        self.assertTrue(tr.ingest({"lat": 48.0, "lon": 11.0, "dev": "one"}, "a", 102.0)[0])
        self.assertTrue(tr.ingest({"lat": 50.0, "lon": 11.0, "dev": "two"}, "b", 108.0)[0])      # one was silent for 5 s
        self.assertEqual(tr.snapshot(108.0)["lat"], 50.0)


class Limits(unittest.TestCase):
    def test_lockout(self):
        lim = bridge.Limiter()
        for i in range(bridge.AUTH_FAILS):
            self.assertFalse(lim.locked("x", 10.0 + i))
            lim.fail("x", 10.0 + i)
        self.assertTrue(lim.locked("x", 20.0))
        self.assertFalse(lim.locked("y", 20.0))
        self.assertFalse(lim.locked("x", 10.0 + bridge.AUTH_WINDOW + bridge.AUTH_FAILS))

    def test_rate(self):
        lim = bridge.Limiter(per_second=5)
        self.assertEqual([lim.rate("x", 1.0 + i * 0.01) for i in range(7)], [True] * 5 + [False] * 2)
        self.assertTrue(lim.rate("x", 2.5))


@unittest.skipUnless(HAVE_OPENSSL, "no openssl")
class Certificates(unittest.TestCase):
    def test_made_once_for_the_address_and_remade_for_another(self):
        with tempfile.TemporaryDirectory() as d:
            cert, key, fp = bridge.ensure_cert(d, "127.0.0.1")
            self.assertEqual(oct(os.stat(key).st_mode & 0o777), oct(0o600))
            cert2, key2, fp2 = bridge.ensure_cert(d, "127.0.0.1")
            self.assertEqual(fp, fp2)
            key_bytes = read_bytes(key)
            _, _, fp3 = bridge.ensure_cert(d, "10.9.8.7")
            self.assertNotEqual(fp, fp3)
            self.assertEqual(read_bytes(key), key_bytes)        # the key stays
            text = subprocess.run(["openssl", "x509", "-in", cert, "-noout", "-ext", "subjectAltName"],
                                  capture_output=True, text=True).stdout
            self.assertIn("10.9.8.7", text)
            _, _, fp4 = bridge.ensure_cert(d, "10.9.8.7", new=True)
            self.assertNotEqual(fp3, fp4)
            self.assertNotEqual(read_bytes(key), key_bytes)

    def test_token(self):
        with tempfile.TemporaryDirectory() as d:
            t = bridge.load_token(d)
            self.assertGreaterEqual(len(t), 20)
            self.assertEqual(bridge.load_token(d), t)
            self.assertNotEqual(bridge.load_token(d, new=True), t)
            self.assertEqual(oct(os.stat(os.path.join(d, "token")).st_mode & 0o777), oct(0o600))


class FakeCan(threading.Thread):
    """tesla-can.py's control port: answers info, records every set."""

    def __init__(self, car="Model 3"):
        super().__init__(daemon=True)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        self.car = car
        self.sets = []
        self.values = {}
        self.lock = threading.Lock()
        self.start()

    def run(self):
        while True:
            try:
                data, addr = self.sock.recvfrom(65536)
            except OSError:
                return
            cmd = json.loads(data)
            if cmd["cmd"] == "info":
                self.sock.sendto(json.dumps({"car": self.car}).encode(), addr)
            elif cmd["cmd"] == "set":
                with self.lock:
                    self.sets.append(cmd)
                    self.values.update(cmd["values"])
                self.sock.sendto(json.dumps({"values": {}}).encode(), addr)

    def get(self):
        with self.lock:
            return dict(self.values)

    def close(self):
        self.sock.close()


class NmeaSink(threading.Thread):
    """GpsManager's port: collects RMC sentences as (lat, lon, knots, course)."""

    def __init__(self):
        super().__init__(daemon=True)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        self.rmc, self.gga = [], []
        self.lock = threading.Lock()
        self.start()

    @staticmethod
    def degrees(value, hemi):
        deg = int(float(value) // 100)
        d = deg + (float(value) - deg * 100) / 60
        return -d if hemi in "SW" else d

    def run(self):
        while True:
            try:
                data, _ = self.sock.recvfrom(65536)
            except OSError:
                return
            for line in data.decode().splitlines():
                body, _, check = line[1:].partition("*")
                c = 0
                for ch in body:
                    c ^= ord(ch)
                assert "%02X" % c == check.strip(), line       # a sentence GpsManager would drop
                f = body.split(",")
                if f[0] == "GPRMC":
                    with self.lock:
                        self.rmc.append((self.degrees(f[3], f[4]), self.degrees(f[5], f[6]), float(f[7]), float(f[8])))
                elif f[0] == "GPGGA":
                    with self.lock:
                        self.gga.append((self.degrees(f[2], f[3]), self.degrees(f[4], f[5]), float(f[9])))

    def last(self, n=1):
        with self.lock:
            return list(self.rmc[-n:])

    def close(self):
        self.sock.close()


class Running:
    """The real phone-bridge.py as a process, with a fake car and an NMEA sink around it."""

    def __init__(self, tls=True, extra=(), car="Model 3"):
        self.dir = tempfile.mkdtemp(prefix="phone-test-")
        self.can, self.nmea = FakeCan(car), NmeaSink()
        self.port = free_port()
        cmd = [sys.executable, os.path.join(HERE, "phone-bridge.py"), "--listen", "127.0.0.1:%d" % self.port,
               "--state-dir", self.dir, "--control", "127.0.0.1:%d" % self.can.port,
               "--gps-target", "127.0.0.1:%d" % self.nmea.port, "--no-keeper", "--qtcar-port", "0",
               "--units", "kmh", "--stale-after", "1.5", "--seed", "10.0,20.0"]
        if not tls:
            cmd.append("--no-tls")
        self.proc = subprocess.Popen(cmd + list(extra), stderr=subprocess.PIPE, text=True)
        self.lines = queue.Queue()
        self.log = []
        threading.Thread(target=self.read, daemon=True).start()
        self.wait_for("listening on")
        self.token = bridge.load_token(self.dir)
        cert = os.path.join(self.dir, "cert.pem")
        scheme = "https" if tls else "http"
        self.url = "%s://127.0.0.1:%d" % (scheme, self.port)
        self.client = fake.Client(self.url, self.token, cafile=cert if tls else None)

    def read(self):
        for line in self.proc.stderr:
            self.log.append(line.rstrip())
            self.lines.put(line)

    def wait_for(self, text, timeout=10):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            try:
                if text in self.lines.get(timeout=0.2):
                    return
            except queue.Empty:
                if self.proc.poll() is not None:
                    raise AssertionError("bridge exited: " + "\n".join(self.log))
        raise AssertionError("no %r in: %s" % (text, "\n".join(self.log)))

    def close(self):
        if self.client.conn:
            self.client.conn.close()
        self.proc.terminate()
        try:
            self.proc.wait(5)
        except subprocess.TimeoutExpired:
            self.proc.kill()
        self.proc.stderr.close()
        self.can.close()
        self.nmea.close()
        shutil.rmtree(self.dir, ignore_errors=True)


def wait_until(check, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        value = check()
        if value:
            return value
        time.sleep(0.05)
    return check()


@unittest.skipUnless(HAVE_OPENSSL, "no openssl")
class Server(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.run_ = Running(tls=True)

    @classmethod
    def tearDownClass(cls):
        cls.run_.close()

    def request(self, method, path, body=None, token=None, raw=None):
        c = fake.Client(self.run_.url, token if token is not None else "", cafile=os.path.join(self.run_.dir, "cert.pem"))
        try:
            if raw is not None:
                c.connect()
                c.conn.request(method, path, body=raw, headers={"Authorization": "Bearer " + self.run_.token,
                                                                "Content-Type": "application/json"})
                r = c.conn.getresponse()
                return r.status, r.read()
            return c.request(method, path, body, token=token is not None)
        finally:
            if c.conn:
                c.conn.close()

    def test_a_web_page_and_certificate_need_no_token(self):
        status, body = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn("Phone position", body)
        self.assertEqual(self.request("GET", "/app.js")[0], 200)
        status, pem = self.request("GET", "/cert.pem")
        self.assertEqual(status, 200)
        self.assertIn("BEGIN CERTIFICATE", pem)
        self.assertNotIn("PRIVATE", pem)

    def test_b_token(self):
        fix = {"lat": 48.0, "lon": 11.0}
        self.assertEqual(self.request("POST", "/api/v1/fix", fix)[0], 401)
        self.assertEqual(self.request("GET", "/api/v1/status")[0], 401)
        status, body = self.request("POST", "/api/v1/fix", fix, token="x" * 22)
        self.assertEqual((status, body["ok"]), (401, False))
        self.assertNotIn(self.run_.token, json.dumps(body))

    def test_c_good_fix_and_status(self):
        status, body = self.request("POST", "/api/v1/fix", {"lat": 48.0, "lon": 11.0, "speed": 10.0, "bearing": 45.0,
                                                           "t": int(time.time() * 1000)}, token=self.run_.token)
        self.assertEqual(status, 200)
        self.assertTrue(body["ok"] and body["used"], body)
        self.assertEqual((body["car"], body["units"], body["speed_ui"]), ("Model 3", "km/h", 36))
        status, st = self.request("GET", "/api/v1/status", token=self.run_.token)
        self.assertEqual(status, 200)
        self.assertTrue(st["connected"])
        self.assertEqual(st["speed_kmh"], 36.0)

    def test_d_bad_requests(self):
        t = self.run_.token
        self.assertEqual(self.request("POST", "/api/v1/fix", {"lat": 99, "lon": 1}, token=t)[0], 400)
        self.assertEqual(self.request("POST", "/api/v1/fix", raw=b"not json")[0], 400)
        self.assertEqual(self.request("POST", "/api/v1/fix", raw=b"x" * (bridge.MAX_BODY + 1))[0], 413)
        self.assertEqual(self.request("GET", "/nothing", token=t)[0], 404)
        self.assertEqual(self.request("POST", "/api/v1/nothing", {}, token=t)[0], 404)

    def test_z_lockout_after_wrong_tokens(self):
        # last: this client address is then locked out for a minute, with the right token too
        codes = [self.request("GET", "/api/v1/status", token="wrong-wrong-wrong-wrong")[0] for _ in range(bridge.AUTH_FAILS + 1)]
        self.assertEqual(codes[0], 401)
        self.assertEqual(codes[-1], 429)        # (earlier tests of this class have used up some)
        self.assertEqual(self.request("GET", "/api/v1/status", token=self.run_.token)[0], 429)
        self.assertEqual(self.request("GET", "/")[0], 200)      # the page itself stays reachable


class Drive(unittest.TestCase):
    """A fake phone drives in a circle: the NMEA the UI gets follows it, the car's gear and speed too."""

    def drive(self, run, seconds, **kw):
        track = fake.Circle((37.4419, -122.1430), 150.0, 40 / 3.6)
        opts = dict(still=0.0, jitter=0.0, alt=30.0, accuracy=5.0, dev="t1", no_speed=False, no_bearing=False, battery=None)
        opts.update(kw)
        ns = type("A", (), opts)
        import random
        rng = random.Random(1)
        start, sent, last = time.monotonic(), [], None
        seq = 0
        while time.monotonic() - start < seconds:
            s = time.monotonic() - start
            seq += 1
            fix = fake.make_fix(track, s, ns, rng, seq)
            status, ans = run.client.post_fix(fix)
            self.assertEqual(status, 200, ans)
            sent.append((fix, ans))
            time.sleep(0.1)
        return sent

    def test_circle(self):
        run = Running(tls=False)
        try:
            sent = self.drive(run, 4.0)
            fix, ans = sent[-1]
            self.assertTrue(ans["used"])
            # the arrow: near the last fix (dead reckoning carries it on by <= 1 m a fix)
            lat, lon, knots, course = wait_until(lambda: [r for r in run.nmea.last(1) if r[2] > 10] and run.nmea.last(1)[0])
            self.assertLess(fake.distance((lat, lon), (fix["lat"], fix["lon"])), 8.0)
            self.assertAlmostEqual(knots * 1.852, 40.0, delta=1.0)
            self.assertAlmostEqual(((course - fix["bearing"] + 180) % 360) - 180, 0.0, delta=3.0)
            # the car
            values = run.can.get()
            self.assertEqual(values["DI_gear"], "D")
            self.assertEqual(values["SIM_driveRailOn"], "true")
            self.assertEqual(values["DI_uiSpeed"], 40)
            self.assertEqual(values["DI_uiSpeedUnits"], "KPH")
            self.assertAlmostEqual(values["DI_vehicleSpeed"], 40.0, delta=0.5)
            self.assertTrue(all(c.get("source") == "phone" for c in run.can.sets))
            # the altitude and the odometer
            self.assertEqual(run.nmea.gga[-1][2], 30.0)
            self.assertGreaterEqual(values["DI_odometer"], 12345.0)
            # the phone goes away: the car stops where it was
            stop_at = run.nmea.last(1)[0]
            time.sleep(2.2)
            self.assertTrue(wait_until(lambda: run.can.get().get("DI_gear") == "P"))
            self.assertEqual(run.can.get()["DI_uiSpeed"], 0)
            lat2, lon2, knots2, _ = run.nmea.last(1)[0]
            self.assertEqual(knots2, 0.0)
            self.assertLess(fake.distance((lat2, lon2), (stop_at[0], stop_at[1])), 5.0)
            self.assertIn("the phone is lost", "\n".join(run.log))
            # and comes back
            self.drive(run, 1.0)
            self.assertTrue(wait_until(lambda: run.can.get().get("DI_gear") == "D"))
        finally:
            run.close()

    def test_without_speed_and_bearing_in_the_fixes(self):
        run = Running(tls=False)
        try:
            self.drive(run, 6.0, no_speed=True, no_bearing=True)
            # no speed, no bearing sent: derived from the positions
            self.assertEqual(run.can.get()["DI_gear"], "D")
            self.assertAlmostEqual(run.can.get()["DI_uiSpeed"], 40, delta=3)
        finally:
            run.close()

    def test_nothing_before_the_first_fix(self):
        run = Running(tls=False)
        try:
            time.sleep(0.6)
            lat, lon, knots, _ = wait_until(lambda: run.nmea.last(1) and run.nmea.last(1)[0])
            self.assertAlmostEqual(lat, 10.0, places=3)      # --seed
            self.assertAlmostEqual(lon, 20.0, places=3)
            self.assertEqual(run.can.get(), {})
        finally:
            run.close()

    def test_model_sx_signals(self):
        run = Running(tls=False, car="Model S/X")
        try:
            self.drive(run, 2.0)
            values = run.can.get()
            self.assertEqual(values["DI_gear"], "D")
            self.assertIn("GTW_vehiclePowerState", values)
            self.assertIn("DI_analogSpeed", values)
        finally:
            run.close()

    def test_second_phone_is_ignored(self):
        run = Running(tls=False)
        try:
            self.drive(run, 0.5)
            status, ans = run.client.post_fix({"lat": 1.0, "lon": 1.0, "dev": "other"})
            self.assertEqual((status, ans["used"]), (200, False))
            self.assertIn("another phone", ans["reason"])
        finally:
            run.close()


@unittest.skipUnless(HAVE_OPENSSL, "no openssl")
class FakePhoneProgram(unittest.TestCase):
    def test_cli_over_tls_with_pinned_fingerprint(self):
        run = Running(tls=True)
        try:
            fp = bridge.fingerprint(os.path.join(run.dir, "cert.pem"))
            out = subprocess.run([sys.executable, os.path.join(HERE, "fake-phone.py"), "--target", run.url, "--token", run.token,
                                  "--fingerprint", fp, "--seconds", "2", "--rate", "5", "--still", "0.5"],
                                 capture_output=True, text=True, timeout=30)
            self.assertEqual(out.returncode, 0, out.stderr)
            self.assertIn("-> 200", out.stdout)
            self.assertIn('"used": true', out.stdout)
            self.assertTrue(wait_until(lambda: run.can.get().get("DI_gear") == "D"))
            # a wrong fingerprint is refused by the client, without sending the token anywhere
            bad = subprocess.run([sys.executable, os.path.join(HERE, "fake-phone.py"), "--target", run.url, "--token", run.token,
                                  "--fingerprint", "00" * 32, "--seconds", "1"], capture_output=True, text=True, timeout=30)
            self.assertIn("fingerprint", bad.stderr)
            # no token: refused
            nope = subprocess.run([sys.executable, os.path.join(HERE, "fake-phone.py"), "--target", run.url, "--token", "x" * 22,
                                   "--insecure", "--seconds", "1"], capture_output=True, text=True, timeout=30)
            self.assertNotEqual(nope.returncode, 0)
            self.assertIn("401", nope.stderr)
        finally:
            run.close()


if __name__ == "__main__":
    unittest.main(verbosity=1)
