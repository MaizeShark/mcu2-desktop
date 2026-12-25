#!/usr/bin/env python3
"""The PC's load during a run, for ./tesla start --debug (DEBUG=1): one line every few seconds.

    sysstats.py LOG_FILE [--interval SECONDS]

Each line is "HH:MM:SS key=value ...":
  load      1-minute load average
  cpu       CPU use of the whole PC in % (100 = all cores busy), iowait the part waiting for disks
  psi_cpu   /proc/pressure/cpu "some" avg10: % of time a task waited for a CPU (sluggishness)
  psi_io, psi_mem  the same for disk I/O and memory
  mhz       mean CPU clock (min-max over the cores), temp the hottest sensor in C
  throttle  thermal throttle events since the last line (Intel)
  mem_mb    memory available, swap_mb swap in use
  gpu       GPU busy % (amdgpu, nvidia-smi); igpu_mhz the Intel GPU's clock
  top       the busiest programs since the last line, by name, in % of one core
Reads only /proc and /sys (no root needed); costs well under 1 % of one core.
"""
import argparse
import glob
import os
import shutil
import signal
import subprocess
import sys
import time

TCK = os.sysconf("SC_CLK_TCK")
NCPU = os.cpu_count() or 1


def read(path, default=""):
    try:
        with open(path) as f:
            return f.read()
    except OSError:
        return default


def cpu_times():
    v = [int(x) for x in read("/proc/stat").split("\n", 1)[0].split()[1:]]
    idle = v[3] + (v[4] if len(v) > 4 else 0)
    return sum(v[:8]), idle, v[4] if len(v) > 4 else 0


def proc_times():
    out = {}
    for d in os.listdir("/proc"):
        if not d.isdigit():
            continue
        s = read(f"/proc/{d}/stat")
        if not s:
            continue
        r = s.rfind(")")
        name = s[s.find("(") + 1:r]
        f = s[r + 2:].split()
        out[int(d)] = (name, int(f[11]) + int(f[12]))
    return out


def psi(kind):
    for line in read(f"/proc/pressure/{kind}").splitlines():
        if line.startswith("some"):
            return float(line.split()[1].split("=")[1])
    return None


def clocks():
    v = []
    for p in glob.glob("/sys/devices/system/cpu/cpu[0-9]*/cpufreq/scaling_cur_freq"):
        try:
            v.append(int(read(p)) // 1000)
        except ValueError:
            pass
    if not v:
        return None
    return f"{sum(v) // len(v)}({min(v)}-{max(v)})"


def temperature():
    best = None
    for p in glob.glob("/sys/class/hwmon/hwmon*/temp*_input") + glob.glob("/sys/class/thermal/thermal_zone*/temp"):
        try:
            t = int(read(p)) / 1000
        except ValueError:
            continue
        if 0 < t < 150 and (best is None or t > best):
            best = t
    return None if best is None else round(best)


def throttle_count():
    n = 0
    for p in glob.glob("/sys/devices/system/cpu/cpu[0-9]*/thermal_throttle/*_throttle_count"):
        try:
            n += int(read(p))
        except ValueError:
            pass
    return n


def memory():
    m = {}
    for line in read("/proc/meminfo").splitlines():
        k, _, v = line.partition(":")
        m[k] = int(v.split()[0]) if v.split() else 0
    return m.get("MemAvailable", 0) // 1024, (m.get("SwapTotal", 0) - m.get("SwapFree", 0)) // 1024


def gpu():
    parts = []
    for p in glob.glob("/sys/class/drm/card[0-9]/device/gpu_busy_percent"):
        b = read(p).strip()
        if b:
            parts.append(f"gpu={b}")
    if NVSMI:
        try:
            r = subprocess.run([NVSMI, "--query-gpu=utilization.gpu", "--format=csv,noheader,nounits"],
                               capture_output=True, text=True, timeout=3).stdout.split()
            if r:
                parts.append(f"gpu={r[0]}")
        except (OSError, subprocess.TimeoutExpired):
            pass
    for p in glob.glob("/sys/class/drm/card[0-9]/gt_act_freq_mhz"):
        f = read(p).strip()
        if f:
            parts.append(f"igpu_mhz={f}")
    return parts


NVSMI = shutil.which("nvidia-smi")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("log")
    ap.add_argument("--interval", type=float, default=5)
    a = ap.parse_args()
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    out = open(a.log, "a", buffering=1)
    out.write(f"# sysstats: {NCPU} CPUs, every {a.interval:g} s; cpu in % of all cores, top in % of one core\n")
    t0, idle0, iow0 = cpu_times()
    p0, w0, th0 = proc_times(), time.monotonic(), throttle_count()
    while True:
        time.sleep(a.interval)
        t1, idle1, iow1 = cpu_times()
        p1, w1, th1 = proc_times(), time.monotonic(), throttle_count()
        dt = max(t1 - t0, 1)
        busy = {}
        for pid, (name, ticks) in p1.items():
            prev = p0.get(pid)
            d = ticks - prev[1] if prev and prev[0] == name else ticks if pid not in p0 else 0
            if d > 0:
                busy[name] = busy.get(name, 0) + d
        secs = (w1 - w0) * TCK
        top = sorted(busy.items(), key=lambda kv: -kv[1])[:8]
        top = ",".join(f"{n.replace(' ', '_').replace(',', '_')}:{round(100 * d / secs)}" for n, d in top
                       if 100 * d / secs >= 1)
        mem, swap = memory()
        f = [time.strftime("%H:%M:%S"), f"load={os.getloadavg()[0]:.2f}",
             f"cpu={round(100 * (dt - (idle1 - idle0)) / dt)}", f"iowait={round(100 * (iow1 - iow0) / dt)}"]
        for k in ("cpu", "io", "memory"):
            v = psi(k)
            if v is not None:
                f.append(f"psi_{k[:3]}={v:g}")
        c, t = clocks(), temperature()
        if c:
            f.append(f"mhz={c}")
        if t is not None:
            f.append(f"temp={t}")
        f.append(f"throttle={th1 - th0}")
        f += [f"mem_mb={mem}", f"swap_mb={swap}"] + gpu() + [f"top={top}"]
        out.write(" ".join(f) + "\n")
        t0, idle0, iow0, p0, w0, th0 = t1, idle1, iow1, p1, w1, th1


if __name__ == "__main__":
    main()
