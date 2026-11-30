#!/usr/bin/env python3
"""The Model 3's AudioWeaver tuning for PC speakers (AUDIO_TUNING, ./tesla audio-tuning).

The firmware's DSP layout (/opt/audioweaver/model3.aws) tunes the 8 amplifier channels for the
car's speakers: per-speaker EQ and crossovers, compressors, a cabin EQ, and time-alignment delays
(front tweeter 1.44 ms ... rear doors 4.1 ms). The host adds those channels back to stereo
(AUDIO_REMIX), and the delays then cancel each other out: comb filtering, notches down to -20 dB
in the mids; the EQ adds +12 dB at 80 Hz and +10 dB at 12 kHz for door speakers (measured in the
sandbox, notes/session20-2026-11-30.md). AudioWeaver takes text commands on TCP 15001
("set_value,Module.field,value", what audiod uses for volume and EQ), so this sets those stages
while it runs:

  flat   delays 0, speaker EQ, compressors and the cabin EQ off (default): within ~2.5 dB from
         30 Hz to 16 kHz. Kept: Tesla's upmix, the limiters, the UI's 5-band EQ, loudness
         compensation at low volume, the speed-dependent EQ, the chimes.
  cabin  the car's speaker and cabin EQ without the delays (no combs, the car's sound balance)
  car    the firmware's values (what the car does)

Watch mode (./tesla start): polls once a second and applies the tuning again when the values
differ, e.g. after AudioWeaver restarted; --state FILE names a file whose content (a tuning name)
overrides the argument, so ./tesla audio-tuning can switch it while it runs.

Firmware 2019.20.4.2 (Model 3). The Model S/X has AudioWeaver built into audiod, without this port.
"""
import argparse
import os
import socket
import sys
import time

DELAYS = ['LFT', 'RFT', 'LFM', 'RFM', 'LFW', 'RFW', 'CF', 'Sub', 'LRS', 'RRS', 'LFH', 'RFH', 'LRD', 'RRD']

# The layout's own values (model3.aws, tdsp_model3_936ca6fb)
CAR = {
    'EnableSpeakerEQ.index': 1,
    'EnableCompressor.index': 1,
    'GlobalEQ____SecondOrderFilterHP1.gain': -3.0,   # 125 Hz, Q 3
    'GlobalEQ____SOF3.gain': -2.0,                   # 3.2 kHz, Q 1.5
    'GlobalEQ____SecondOrderFilterHP2.gain': -2.0,   # 48 Hz, Q 2.5
}
CAR.update({f'DelayDSPC____{s}.currentDelayTime': ms for s, ms in zip(
    DELAYS, [1.44166672, 1.44166672, 0.741666675, 0.741666675, 0.5, 0.5, 0.24166666, 0.0,
             4.4000001, 4.4000001, 3.14166665, 3.14166665, 4.0999999, 4.0999999])})

NO_DELAYS = {f'DelayDSPC____{s}.currentDelayTime': 0.0 for s in DELAYS}
TUNINGS = {
    'car': CAR,
    'cabin': {**CAR, **NO_DELAYS},
    'flat': {**CAR, **NO_DELAYS, 'EnableSpeakerEQ.index': 0, 'EnableCompressor.index': 0,
             'GlobalEQ____SecondOrderFilterHP1.gain': 0.0, 'GlobalEQ____SOF3.gain': 0.0,
             'GlobalEQ____SecondOrderFilterHP2.gain': 0.0},
}


def log(msg):
    print(time.strftime('%H:%M:%S'), msg, flush=True)


class AWE:
    def __init__(self, host, port):
        self.addr = (host, port)

    def __enter__(self):
        self.sock = socket.create_connection(self.addr, timeout=2)
        self.buf = b''
        return self

    def __exit__(self, *exc):
        self.sock.close()

    def cmd(self, line):
        """One command; the reply ("success,<addr>,<type>,<value>" or "failed,<why>") as a list."""
        self.sock.sendall(line.encode() + b'\n')
        while b'\n' not in self.buf:
            data = self.sock.recv(4096)
            if not data:
                raise ConnectionError('AudioWeaver closed the connection')
            self.buf += data
        reply, self.buf = self.buf.split(b'\n', 1)
        return reply.decode(errors='replace').strip().split(',')


def apply(awe, tuning, quiet=False):
    """Set what differs. Returns the number of values changed; raises KeyError for unknown modules."""
    changed = 0
    for name, want in TUNINGS[tuning].items():
        r = awe.cmd(f'get_value,{name}')
        if r[0] != 'success':
            raise KeyError(f'{name}: {",".join(r)}')
        if abs(float(r[-1]) - want) < 1e-4:
            continue
        r = awe.cmd(f'set_value,{name},{want}')
        if r[0] != 'success':
            raise KeyError(f'set {name}: {",".join(r)}')
        changed += 1
    return changed


def wanted(args):
    if args.state:
        try:
            with open(args.state) as f:
                name = f.read().strip()
            if name in TUNINGS:
                return name
        except OSError:
            pass
    return args.tuning


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    p.add_argument('tuning', nargs='?', default='flat', choices=sorted(TUNINGS))
    p.add_argument('--host', default='127.0.0.1')
    p.add_argument('--port', type=int, default=15001)
    p.add_argument('--watch', type=float, metavar='SECONDS', help='keep it applied, check every SECONDS')
    p.add_argument('--state', metavar='FILE', help='a file with the tuning name (overrides the argument)')
    args = p.parse_args()

    if not args.watch:
        try:
            with AWE(args.host, args.port) as awe:
                n = apply(awe, wanted(args))
        except OSError as e:
            sys.exit(f'awe-tune: no AudioWeaver on {args.host}:{args.port} ({e})')
        except KeyError as e:
            sys.exit(f'awe-tune: this layout is different: {e}')
        print(f'{wanted(args)}: {n} values changed')
        return

    current, reachable = None, None
    while True:
        tuning = wanted(args)
        try:
            with AWE(args.host, args.port) as awe:
                n = apply(awe, tuning)
            if not reachable:
                log(f'AudioWeaver on {args.host}:{args.port}')
            reachable = True
            if n or tuning != current:
                why = 'switched to' if current and tuning != current else 'applied'
                log(f'{why} {tuning} ({n} values set)')
            current = tuning
        except OSError as e:
            if reachable is not False:
                log(f'waiting for AudioWeaver ({e})')
            reachable = False
        except KeyError as e:
            log(f'this layout is different, giving up: {e}')
            return
        time.sleep(args.watch)


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        pass
