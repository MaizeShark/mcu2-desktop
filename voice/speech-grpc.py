#!/usr/bin/env python3
"""Local speech recognition for the 2023 Model 3's voice commands (firmware 2023.12.1.1).

QtCarSpeechRecognizer records `alsasrc device=pcm.app_in_voice`, packs it as Ogg Opus
(opusenc audio-type=2048 ! oggmux) and opens a bidirectional gRPC stream
/tesla.media.api.v1.services.media.Media/Speech on Tesla's media server. This is a stand-in for
that one method, plain text HTTP/2 on 127.0.0.1; the recognizer is pointed here with
settings.conf `[speech_rec] grpc_server=127.0.0.1:8096` and `use_ssl=false`. Every response it
gets, the recognizer hands on to QtCar, which runs the actions in it.

  Request  (tesla.media.api.v1.rpcs.entities.speech): rpc_context, then one of
           init{voice_session_id, ...} | input_audio (the Ogg stream, in pieces) | input_text
  Response speech_result{speech_actions{actions[]}, is_final}, response_id

The audio goes through voice-server.py's decoder, endpointer and whisper.cpp. The answer is an
UpdateTranscriptAction and, for the English commands below, one action more (intent()).

The messages are encoded with the car's own descriptors (mediaserver/pbschema.py), carved from
your image into the untracked mediaserver/work/desc: `--rootfs ROOT`, or media_server.py did it.
Needs the h2 package: voice/setup-speech-grpc.sh, then voice/work/venv/bin/python this file.
"""

import argparse
import gzip
import importlib.util
import json
import os
import re
import signal
import socket
import socketserver
import struct
import sys
import threading
import time
import urllib.parse

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(HERE, "../mediaserver"))

try:
    import h2.config
    import h2.connection
    import h2.events
    import h2.exceptions
except ImportError:
    sys.exit("speech-grpc: no h2 package: run voice/setup-speech-grpc.sh, "
             "then voice/work/venv/bin/python voice/speech-grpc.py")
import pbschema

_spec = importlib.util.spec_from_file_location("voice_server", os.path.join(HERE, "voice-server.py"))
vs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(vs)
log = vs.log

METHOD = "/tesla.media.api.v1.services.media.Media/Speech"
REQUEST = "tesla.media.api.v1.rpcs.entities.speech.Request"
RESPONSE = "tesla.media.api.v1.rpcs.entities.speech.Response"
DESC = os.path.join(HERE, "../mediaserver/work/desc")
MAX_MESSAGE = 4 << 20
OK, INVALID_ARGUMENT, UNIMPLEMENTED = 0, 3, 12


def load_schema(desc, rootfs=None):
    if rootfs:
        lib = os.path.join(rootfs, "usr/tesla/UI/lib/libQtCarMediaV2.so")
        with open(os.path.realpath(lib), "rb") as f:
            blobs = pbschema.carve(f.read())
        if blobs:
            pbschema.save_carved(blobs, desc)
    if not os.path.isdir(desc):
        sys.exit(f"speech-grpc: no descriptors in {desc}: pass --rootfs ROOT (a 2023.12.1.1 Model 3 image)")
    schema = pbschema.Schema(pbschema.load_carved(desc))
    for name in (REQUEST, RESPONSE):
        if name not in schema.messages:
            sys.exit(f"speech-grpc: {desc} has no {name}: carve again with --rootfs ROOT")
    return schema


def intent(text):
    """transcript -> one Action (besides the transcript) or None. English only."""
    t = re.sub(r"^(please|hey tesla|ok tesla)[,\s]+", "", text.strip(), flags=re.I)
    t = re.sub(r"[,\s]+please$", "", t, flags=re.I).rstrip(".!?,")
    m = re.match(r"(?:navigate|drive|take me|directions?)(?:\s+to)?\s+(.+)", t, re.I)
    if m:
        place = m.group(1)
        fav = {"home": "favorite_place_home", "work": "favorite_place_work"}.get(place.lower())
        return {"navigation_start_action": {"favorite_place": fav} if fav else {"search_place": place}}
    m = re.match(r"(?:call|phone|dial)\s+(.+)", t, re.I)
    if m:
        who = m.group(1)
        if re.fullmatch(r"\+?[\d\s()\-.]{3,}", who):
            return {"phone_call_start_action": {"phone_number": re.sub(r"[^\d+]", "", who)}}
        return {"phone_call_start_action": {"contact": who}}
    if re.fullmatch(r"(?:play|resume)(?: (?:the )?music)?", t, re.I):
        return {"media_play_action": {}}
    m = re.match(r"(?:play|listen to)\s+(.+)", t, re.I)
    if m:
        return {"media_search_action": {"search_string": m.group(1), "autoplay_result": True}}
    return None


def result(text, final, response_id):
    """Response as a dict; no text = "nothing heard" (a result without actions)"""
    actions = []
    if text:
        actions.append({"update_transcript_action": {"transcript": text, "is_final": final}})
        a = intent(text) if final else None
        if a:
            actions.append(a)
    return {"speech_result": {"speech_actions": {"actions": actions}, "is_final": final},
            "response_id": response_id}


def frame(body):
    return struct.pack(">BI", 0, len(body)) + body


def short(obj, limit=600):
    s = json.dumps(obj, default=lambda b: f"<{len(b)} bytes>", ensure_ascii=False)
    return s if len(s) <= limit else s[:limit] + f"... ({len(s)} chars)"


class Call:
    """one Speech stream"""

    def __init__(self, conn, sid, encoding):
        self.conn, self.sid, self.encoding = conn, sid, encoding
        self.app = conn.server.app
        self.buf = bytearray()
        self.listener = None
        self.audio = 0                  # bytes of input_audio
        self.chunks = 0
        self.lang = self.app.args.lang
        self.answered = False
        self.lock = threading.Lock()

    def data(self, data):
        self.buf += data
        while len(self.buf) >= 5 and not self.answered:
            compressed, n = struct.unpack_from(">BI", self.buf)
            if n > MAX_MESSAGE:
                return self.status(INVALID_ARGUMENT, "message too large")
            if len(self.buf) < 5 + n:
                break
            body = bytes(self.buf[5:5 + n])
            del self.buf[:5 + n]
            try:
                if compressed:
                    if self.encoding != "gzip":
                        return self.status(UNIMPLEMENTED, f"grpc-encoding {self.encoding}")
                    body = gzip.decompress(body)
                self.message(self.app.schema.decode(REQUEST, body))
            except Exception as e:
                log(f"[{self.sid}] bad request ({n} bytes):", repr(e))
                return self.status(INVALID_ARGUMENT, "bad request")

    def message(self, req):
        audio = req.pop("input_audio", None)
        if req:
            log(f"[{self.sid}] request {short(req)}")
        if "input_text" in req:
            self.answer(req["input_text"])
        if audio is None:
            return
        self.chunks += 1
        self.audio += len(audio)
        log(f"[{self.sid}] request input_audio #{self.chunks}: {len(audio)} bytes"
            + (f", starts {audio[:8].hex()}" if self.chunks == 1 else ""))
        if self.listener is None:
            if not audio:
                return
            if not audio.startswith(b"OggS"):
                log(f"[{self.sid}] not an Ogg stream (another speech_rec/opus_pipeline?): ffmpeg has to guess")
            ctype = "audio/ogg" if audio.startswith(b"OggS") else "audio/unknown"
            self.listener = vs.Listener(self.app.rec, self.app.args, ctype, self.lang, self.answer)
        self.listener.write(audio)

    def end_of_audio(self):
        """the car has half-closed (WritesDone)"""
        log(f"[{self.sid}] end of requests, {self.audio} bytes of audio in {self.chunks} pieces")
        if self.listener:
            threading.Thread(target=self.listener.close, daemon=True).start()
        else:
            self.answer(None)

    def cancel(self):
        self.answered = True
        if self.listener:
            threading.Thread(target=self.listener.close, args=(True,), daemon=True).start()

    def answer(self, text):
        """the final result, then the end of the stream (once)"""
        with self.lock:
            if self.answered:
                return
            self.answered = True
        resp = result(text, True, self.app.next_id())
        log(f"[{self.sid}] response {short(resp)}")
        self.conn.finish(self.sid, frame(self.app.schema.encode(RESPONSE, resp)), OK)
        if self.listener:       # stop the decoder; harmless if close() is what called us
            threading.Thread(target=self.listener.close, args=(True,), daemon=True).start()

    def status(self, code, message):
        with self.lock:
            if self.answered:
                return
            self.answered = True
        log(f"[{self.sid}] grpc-status {code}: {message}")
        self.conn.finish(self.sid, b"", code, message)


class Connection(socketserver.BaseRequestHandler):
    def setup(self):
        self.lock = threading.Lock()            # h2's state and the socket's writes
        self.h2 = h2.connection.H2Connection(h2.config.H2Configuration(client_side=False, header_encoding="utf-8"))
        self.calls = {}

    def flush(self):
        data = self.h2.data_to_send()
        if data:
            self.request.sendall(data)

    def finish(self, sid=None, data=b"", code=OK, message=""):
        """answer and close stream sid (socketserver also calls this without arguments)"""
        if sid is None:
            return
        trailers = [("grpc-status", str(code))]
        if message:
            trailers.append(("grpc-message", urllib.parse.quote(message)))
        with self.lock:
            try:
                if data:
                    self.h2.send_data(sid, data)        # small: fits the flow control window
                self.h2.send_headers(sid, trailers, end_stream=True)
                self.flush()
            except (OSError, h2.exceptions.H2Error) as e:
                log(f"[{sid}] could not answer:", repr(e))

    def request_received(self, ev):
        head = dict(ev.headers)
        path = head.get(":path")
        log(f"[{ev.stream_id}] {head.get(':method')} {path} from {head.get('user-agent', '?')}, "
            f"metadata: {', '.join(k for k in head if not k.startswith(':'))}")     # names: no tokens
        self.h2.send_headers(ev.stream_id, [(":status", "200"), ("content-type", "application/grpc+proto")])
        call = Call(self, ev.stream_id, head.get("grpc-encoding", "identity"))
        if path != METHOD:
            return call
        self.calls[ev.stream_id] = call
        return None

    def handle(self):
        with self.lock:
            self.h2.initiate_connection()
            self.flush()
        try:
            while True:
                data = self.request.recv(65536)
                if not data:
                    break
                todo = []           # run outside the lock: they may answer
                with self.lock:
                    for ev in self.h2.receive_data(data):
                        if isinstance(ev, h2.events.RequestReceived):
                            unknown = self.request_received(ev)
                            if unknown:
                                todo.append((unknown.status, UNIMPLEMENTED, "not implemented here"))
                        elif isinstance(ev, h2.events.DataReceived):
                            self.h2.acknowledge_received_data(ev.flow_controlled_length, ev.stream_id)
                            if ev.stream_id in self.calls:
                                todo.append((self.calls[ev.stream_id].data, ev.data))
                        elif isinstance(ev, h2.events.StreamEnded) and ev.stream_id in self.calls:
                            todo.append((self.calls.pop(ev.stream_id).end_of_audio,))
                        elif isinstance(ev, h2.events.StreamReset) and ev.stream_id in self.calls:
                            log(f"[{ev.stream_id}] cancelled by the client (code {ev.error_code})")
                            todo.append((self.calls.pop(ev.stream_id).cancel,))
                    self.flush()
                for f, *a in todo:
                    f(*a)
        except (OSError, h2.exceptions.H2Error) as e:
            log("connection:", repr(e))
        finally:
            for c in self.calls.values():
                c.cancel()


class Server(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True


class App:
    def __init__(self, args, schema):
        self.args, self.schema = args, schema
        self.rec = vs.Recognizer(args)
        self.ids, self.lock = 0, threading.Lock()

    def next_id(self):
        with self.lock:
            self.ids += 1
            return self.ids


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--port", type=int, default=int(os.environ.get("SPEECH_PORT", 8096)))
    ap.add_argument("--desc", default=DESC, help="the carved descriptors (default: mediaserver/work/desc)")
    ap.add_argument("--rootfs", help="carve them from this rootfs' libQtCarMediaV2 first")
    ap.add_argument("--lang", default=os.environ.get("VOICE_LANG", "en"), help="the spoken language")
    ap.add_argument("--fake", metavar="TEXT", help="answer every command with TEXT (testing without whisper)")
    ap.add_argument("--whisper", help="whisper-cli (default as for voice-server.py)")
    ap.add_argument("--whisper-server", help="whisper-server (default: the one next to whisper-cli)")
    ap.add_argument("--whisper-port", type=int, default=8098)
    ap.add_argument("--no-server", action="store_true", help="whisper-cli once per command")
    ap.add_argument("--model", default=os.environ.get("VOICE_MODEL", "base"))
    ap.add_argument("--prompt", default=os.environ.get("VOICE_PROMPT"))
    ap.add_argument("--threads", type=int, default=max(1, min(4, (os.cpu_count() or 2) // 2)))
    ap.add_argument("--save", metavar="DIR", help="keep every command's audio as a WAV file here")
    ap.add_argument("--vad-db", type=float, default=10)
    ap.add_argument("--vad-end-ms", type=int, default=800)
    ap.add_argument("--vad-wait", type=float, default=6)
    a = ap.parse_args()
    schema = load_schema(a.desc, a.rootfs)
    vs.find_whisper(a, "speech-grpc")
    listen, a.port = a.port, a.whisper_port - 1     # voice-server's Whisper runs whisper-server on port+1
    app = App(a, schema)
    srv = Server(("127.0.0.1", listen), Connection)
    srv.app = app
    log(f"speech gRPC server on 127.0.0.1:{listen}, " +
        (f"fake answers" if a.fake is not None else f"{a.whisper_server or a.whisper} with {a.model}"))
    if app.rec.whisper:
        threading.Thread(target=app.rec.whisper.server, daemon=True).start()     # load the model now
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        srv.serve_forever()
    except (KeyboardInterrupt, SystemExit):
        pass
    finally:
        if app.rec.whisper:
            app.rec.whisper.stop()


if __name__ == "__main__":
    main()
