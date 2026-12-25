#!/usr/bin/env python3
"""speech-grpc.py with --fake, spoken to by a small gRPC client (h2).

  voice/work/venv/bin/python voice/test_speech_grpc.py [DESCRIPTOR_DIR]

Skips without h2, ffmpeg (with libopus) or the carved descriptors (mediaserver/work/desc)."""

import importlib.util
import os
import socket
import struct
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.realpath(__file__))


def skip(why):
    print("SKIP:", why)
    sys.exit(0)


try:
    import h2.connection
    import h2.events
except ImportError:
    skip("no h2 package: voice/setup-speech-grpc.sh, then voice/work/venv/bin/python")

desc = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "../mediaserver/work/desc")
if not os.path.isdir(desc):
    skip(f"no descriptors in {desc} (python3 voice/speech-grpc.py --rootfs ROOT carves them)")

spec = importlib.util.spec_from_file_location("speech_grpc", os.path.join(HERE, "speech-grpc.py"))
sg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sg)
schema = sg.load_schema(desc)


def ogg(source, seconds):
    """Ogg Opus as the car's pipeline makes it, from an ffmpeg source"""
    r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", source, "-t",
                        str(seconds), "-ac", "1", "-ar", "48000", "-c:a", "libopus", "-application", "voip",
                        "-page_duration", "100000", "-f", "ogg", "pipe:1"], capture_output=True)
    if r.returncode:
        skip("ffmpeg can't make Ogg Opus: " + r.stderr.decode()[-200:])
    return r.stdout


def call(port, requests, half_close=True, path=sg.METHOD):
    """-> ([Response dicts], grpc-status)"""
    s = socket.create_connection(("127.0.0.1", port), timeout=20)
    c = h2.connection.H2Connection()
    c.initiate_connection()
    c.send_headers(1, [(":method", "POST"), (":scheme", "http"), (":path", path), (":authority", "127.0.0.1"),
                       ("content-type", "application/grpc"), ("te", "trailers")])
    for r in requests:
        data = sg.frame(schema.encode(sg.REQUEST, r))
        while data:
            n = min(len(data), c.local_flow_control_window(1), c.max_outbound_frame_size)
            assert n > 0, "no flow control window"
            c.send_data(1, data[:n])
            data = data[n:]
        s.sendall(c.data_to_send())
        time.sleep(0.02)
    if half_close:
        c.end_stream(1)
    s.sendall(c.data_to_send())
    body, status, ended = bytearray(), None, False
    while not ended:
        data = s.recv(65536)
        assert data, "connection closed early"
        for ev in c.receive_data(data):
            if isinstance(ev, h2.events.DataReceived):
                body += ev.data
            elif isinstance(ev, h2.events.TrailersReceived):
                status = int(dict(ev.headers)[b"grpc-status"])
            elif isinstance(ev, h2.events.StreamEnded):
                ended = True
        s.sendall(c.data_to_send())
    s.close()
    out = []
    while body:
        _, n = struct.unpack_from(">BI", body)
        out.append(schema.decode(sg.RESPONSE, bytes(body[5:5 + n])))
        del body[:5 + n]
    return out, status


def actions(responses):
    assert len(responses) == 1, responses
    r = responses[0]["speech_result"]
    assert r["is_final"], r
    assert "_unknown" not in str(r)
    return r["speech_actions"].get("actions", [])


def pieces(data, n=700):
    return [{"input_audio": data[i:i + n]} for i in range(0, len(data), n)]


# the intents survive the schema
for text, want in [("Navigate to Berlin Central Station.", {"navigation_start_action": {"search_place": "Berlin Central Station"}}),
                   ("drive home", {"navigation_start_action": {"favorite_place": "favorite_place_home"}}),
                   ("call Anna", {"phone_call_start_action": {"contact": "Anna"}}),
                   ("Call 0170 1234567", {"phone_call_start_action": {"phone_number": "01701234567"}}),
                   ("play some jazz", {"media_search_action": {"search_string": "some jazz", "autoplay_result": True}}),
                   ("play", {"media_play_action": {}}),
                   ("what's the weather", None)]:
    got = schema.decode(sg.RESPONSE, schema.encode(sg.RESPONSE, sg.result(text, True, 1)))
    a = got["speech_result"]["speech_actions"]["actions"]
    assert a[0]["update_transcript_action"]["transcript"] == text
    assert (a[1:] == [want]) if want else len(a) == 1, (text, a)
print("ok intents")

with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
server = subprocess.Popen([sys.executable, os.path.join(HERE, "speech-grpc.py"), "--port", str(port),
                           "--desc", desc, "--fake", "navigate to the airport"])
try:
    for _ in range(100):
        try:
            socket.create_connection(("127.0.0.1", port), timeout=1).close()
            break
        except OSError:
            assert server.poll() is None, "server exited"
            time.sleep(0.1)
    init = {"init": {"voice_session_id": 7, "init_context_token": "t"}}
    # 1 s quiet noise, 1.5 s loud, 2 s quiet: the server ends the command itself, no half-close
    speech = ogg("aevalsrc=(random(0)-0.5)*(if(between(t\\,1\\,2.5)\\,0.8\\,0.004)):s=48000", 4.5)
    out, status = call(port, [init] + pieces(speech), half_close=False)
    got = actions(out)
    assert status == 0 and got[0]["update_transcript_action"]["transcript"] == "navigate to the airport", got
    assert got[1] == {"navigation_start_action": {"search_place": "the airport"}}, got
    print("ok audio, ended by the endpointer")
    # the car stops sending first (button let go)
    out, status = call(port, [init] + pieces(speech[:len(speech) // 2]))
    assert status == 0 and actions(out), out
    print("ok audio, ended by the client")
    # silence: a result without actions ("try again")
    out, status = call(port, [init] + pieces(ogg("anullsrc=r=48000:cl=mono", 2)))
    assert status == 0 and actions(out) == [], out
    print("ok silence")
    out, status = call(port, [init, {"input_text": "call Bob"}], half_close=False)
    assert status == 0 and actions(out)[1] == {"phone_call_start_action": {"contact": "Bob"}}, out
    print("ok input_text")
    out, status = call(port, [], path="/tesla.media.api.v1.services.media.Media/Other")
    assert status == 12 and not out, (status, out)
    print("ok unknown method")
    assert server.poll() is None
finally:
    server.terminate()
    server.wait(5)
