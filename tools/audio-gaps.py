#!/usr/bin/env python3
"""Find dropouts in a recording of the audio chain (AUDIO_DUMP=PREFIX ./tesla start ... writes
PREFIX-HHMMSS-8ch.raw, AudioWeaver's output as S32_LE x8, and PREFIX-HHMMSS-2ch.raw, what is sent to
the speakers as S16_LE x2, both 48 kHz).  A gap is a run of exact-zero frames of at least --min-ms
with music playing before and after it (within --around-ms).  Prints counts, a histogram of the
lengths and the first gaps with their time, per file.
usage: audio-gaps.py FILE [FILE...] [--min-ms 1] [--around-ms 30]"""
import argparse, os, sys
import numpy as np

SR = 48000

def load(path):
    if path.endswith('-8ch.raw') or '8ch' in os.path.basename(path):
        a = np.fromfile(path, dtype='<i4'); ch = 8; full = 2**31
    else:
        a = np.fromfile(path, dtype='<i2'); ch = 2; full = 2**15
    a = a[:len(a) // ch * ch].reshape(-1, ch)
    return a, full

def runs(mask):
    """(start, length) of the True runs of a boolean array"""
    d = np.diff(np.concatenate(([0], mask.view(np.int8), [0])))
    s = np.where(d == 1)[0]; e = np.where(d == -1)[0]
    return s, e - s

def main():
    ap = argparse.ArgumentParser(); ap.add_argument('files', nargs='+')
    ap.add_argument('--min-ms', type=float, default=1.0); ap.add_argument('--around-ms', type=float, default=30.0)
    o = ap.parse_args()
    for path in o.files:
        a, full = load(path)
        if len(a) < SR:
            print(f'{path}: too short'); continue
        zero = (a == 0).all(axis=1)
        loud = (np.abs(a).max(axis=1) / full) > 2e-4
        # "playing" = some loud frame within +-around ms (a cumulative sum makes this cheap)
        w = int(o.around_ms * SR / 1000); c = np.concatenate(([0], np.cumsum(loud)))
        idx = np.arange(len(a)); lo = np.maximum(idx - w, 0); hi = np.minimum(idx + w, len(a))
        # a zero frame is inside music if there is signal before AND after it
        before = (c[idx] - c[lo]) > 0; after = (c[hi] - c[np.minimum(idx + 1, len(a))]) > 0
        inside = zero & before & after
        s, n = runs(inside); keep = n >= o.min_ms * SR / 1000; s, n = s[keep], n[keep]
        play = loud.sum() / SR
        print(f'{path}: {len(a)/SR:.0f} s, {play:.0f} s with signal, {len(s)} gaps >= {o.min_ms} ms')
        if len(s):
            ms = n * 1000 / SR
            for lo_, hi_ in ((1, 3), (3, 10), (10, 50), (50, 1e9)):
                k = ((ms >= lo_) & (ms < hi_)).sum()
                if k: print(f'    {lo_:g}-{hi_:g} ms: {k}')
            print('    first:', ', '.join(f'{x/SR:.2f}s({y*1000/SR:.0f}ms)' for x, y in list(zip(s, n))[:12]))
            print(f'    total {ms.sum():.0f} ms = {100*ms.sum()/1000/max(play,1):.2f} % of the playing time')

if __name__ == '__main__':
    main()
