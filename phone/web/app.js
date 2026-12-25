"use strict";
// The phone's position -> the PC (phone-bridge.py, docs/phone.md): watchPosition, one POST per fix.
(() => {
  const $ = id => document.getElementById(id);
  const store = window.localStorage;
  const KEY_TOKEN = "tmcu.token", KEY_DEV = "tmcu.dev", KEY_KEEP = "tmcu.keepOn", KEY_BAT = "tmcu.sendBat";

  // the pairing link carries the token in its fragment (never sent to a server): keep it, hide it
  const frag = new URLSearchParams(location.hash.slice(1));
  if (frag.get("t")) {
    store.setItem(KEY_TOKEN, frag.get("t"));
    history.replaceState(null, "", location.pathname);
  }
  let token = store.getItem(KEY_TOKEN) || "";
  let dev = store.getItem(KEY_DEV);
  if (!dev) {
    const b = new Uint8Array(6);
    (window.crypto || {}).getRandomValues ? crypto.getRandomValues(b) : b.forEach((_, i) => b[i] = Math.random() * 256);
    dev = "web-" + Array.from(b, x => x.toString(16).padStart(2, "0")).join("");
    store.setItem(KEY_DEV, dev);
  }
  $("token").value = token;
  $("keepOn").checked = store.getItem(KEY_KEEP) !== "0";
  $("sendBat").checked = store.getItem(KEY_BAT) !== "0";

  let watchId = null, running = false;
  let pending = null, inflight = false, retryTimer = null, backoff = 0;
  let sent = 0, lastFixAt = 0, wakeLock = null, battery = null;

  function state(text, cls) { const s = $("state"); s.textContent = text; s.className = "state " + cls; }
  function show(id, text) { $(id).textContent = text; }
  const num = (x, d) => (x === null || x === undefined || !isFinite(x)) ? "-" : x.toFixed(d);

  // Geolocation is only given to secure contexts: https (any certificate the browser accepted) or localhost
  if (!window.isSecureContext) {
    const n = $("secure");
    n.hidden = false;
    n.textContent = "This page is not a secure context, so the browser will not give it the position. " +
      "Open it with https:// (accept the certificate once), or from localhost over a cable (adb reverse).";
  }
  if (!("geolocation" in navigator)) {
    $("secure").hidden = false;
    $("secure").textContent = "This browser has no Geolocation API.";
  }

  if (navigator.getBattery) {      // Chrome on Android; not Safari
    navigator.getBattery().then(b => { battery = b; }).catch(() => {});
  }

  async function requestWake() {
    if (!$("keepOn").checked) { show("wake", "off (your setting)"); return; }
    if (!("wakeLock" in navigator)) { show("wake", "not supported here: turn the screen timeout off"); return; }
    try {
      wakeLock = await navigator.wakeLock.request("screen");
      show("wake", "kept on");
      wakeLock.addEventListener("release", () => { wakeLock = null; if (running) show("wake", "released"); });
    } catch (e) {
      show("wake", "refused (" + (e.name || e) + ")");
    }
  }
  document.addEventListener("visibilitychange", () => {
    if (running && document.visibilityState === "visible" && !wakeLock) requestWake();
  });

  function onPosition(p) {
    const c = p.coords;
    const fix = { v: 1, t: Math.round(p.timestamp), lat: c.latitude, lon: c.longitude, src: "web", dev };
    if (c.altitude !== null) fix.alt = c.altitude;
    if (c.accuracy !== null) fix.acc = c.accuracy;
    if (c.altitudeAccuracy !== null) fix.vacc = c.altitudeAccuracy;
    if (c.speed !== null && isFinite(c.speed)) fix.speed = c.speed;
    if (c.heading !== null && isFinite(c.heading)) fix.bearing = c.heading;
    if (battery && $("sendBat").checked) { fix.bat = Math.round(battery.level * 100); fix.charging = battery.charging; }
    lastFixAt = Date.now();
    show("pos", c.latitude.toFixed(6) + ", " + c.longitude.toFixed(6));
    show("acc", num(c.accuracy, 0) + " m");
    show("phonespeed", c.speed === null ? "-" : num(c.speed * 3.6, 1) + " km/h");
    show("heading", c.heading === null || !isFinite(c.heading) ? "-" : Math.round(c.heading) + "°");
    show("alt", c.altitude === null ? "-" : num(c.altitude, 0) + " m");
    pending = fix;     // only the newest matters
    send();
  }

  function onError(e) {
    if (e.code === 1) {
      state("No permission", "err");
      show("answer", "Location is denied for this site. iPhone: Settings > Privacy > Location Services > Safari Websites. Android: the lock icon in the address bar > Permissions.");
    } else if (e.code === 2) {
      state("No position", "warn");
      show("answer", "The phone has no position (indoors? Location switched off?)");
    } else {
      state("Waiting for a fix", "warn");      // timeout: watchPosition goes on
    }
  }

  async function send() {
    if (inflight || retryTimer || !pending) return;
    const fix = pending;
    pending = null;
    inflight = true;
    const ctl = new AbortController();
    const timer = setTimeout(() => ctl.abort(), 8000);
    try {
      const r = await fetch("/api/v1/fix", {
        method: "POST", cache: "no-store", signal: ctl.signal,
        headers: { "Authorization": "Bearer " + token, "Content-Type": "application/json" },
        body: JSON.stringify(fix),
      });
      if (r.status === 401) {
        $("auth").hidden = false;
        $("auth").textContent = "The token is wrong or missing. Scan the QR code from ./tesla phone again, or paste the token under Settings.";
        state("Not paired", "err");
        show("answer", "401");
        backoff = 5;
        throw new Error("401");
      }
      $("auth").hidden = true;
      if (r.status === 429) {
        backoff = Number(r.headers.get("Retry-After")) || 5;
        throw new Error("429, too many requests");
      }
      if (!r.ok) throw new Error("HTTP " + r.status);
      const j = await r.json();
      sent++;
      backoff = 0;
      show("sent", String(sent));
      show("speed", j.speed_ui === null || j.speed_ui === undefined ? "--" : String(j.speed_ui));
      show("units", j.units || "");
      show("car", j.car ? "(" + j.car + ")" : "");
      show("answer", j.used ? "used" : "not used: " + (j.reason || "?"));
      state(j.used ? "Sending" : "Not used", j.used ? "on" : "warn");
    } catch (e) {
      if (e.message !== "401") show("answer", e.name === "AbortError" ? "no answer from the PC" : String(e.message || e));
      if (e.message !== "401") state("PC not reachable", "err");
      backoff = backoff ? Math.min(backoff * 2, 10) : 1;
      retryTimer = setTimeout(() => { retryTimer = null; send(); }, backoff * 1000);
    } finally {
      clearTimeout(timer);
      inflight = false;
      if (pending && !retryTimer) send();
    }
  }

  function start() {
    token = $("token").value.trim();
    store.setItem(KEY_TOKEN, token);
    store.setItem(KEY_KEEP, $("keepOn").checked ? "1" : "0");
    store.setItem(KEY_BAT, $("sendBat").checked ? "1" : "0");
    if (!token) { $("auth").hidden = false; $("auth").textContent = "No token: open the link from ./tesla phone (or paste the token under Settings)."; return; }
    if (!("geolocation" in navigator)) return;
    running = true;
    $("toggle").textContent = "Stop";
    $("toggle").className = "running";
    state("Waiting for a fix", "warn");
    watchId = navigator.geolocation.watchPosition(onPosition, onError, { enableHighAccuracy: true, maximumAge: 0, timeout: 30000 });
    requestWake();
  }

  function stop() {
    running = false;
    if (watchId !== null) navigator.geolocation.clearWatch(watchId);
    watchId = null;
    pending = null;
    if (wakeLock) wakeLock.release().catch(() => {});
    wakeLock = null;
    $("toggle").textContent = "Start";
    $("toggle").className = "";
    state("Stopped", "off");
    show("wake", "-");
  }

  $("toggle").addEventListener("click", () => running ? stop() : start());
  $("token").addEventListener("change", () => { token = $("token").value.trim(); store.setItem(KEY_TOKEN, token); });

  setInterval(() => {
    if (!running || !lastFixAt) return;
    const age = (Date.now() - lastFixAt) / 1000;
    show("age", age < 1.5 ? "now" : Math.round(age) + " s ago");
    if (age > 6) {
      show("speed", "0");      // the bridge has stopped the car by now
      state(document.visibilityState === "hidden" ? "In the background: no positions" : "No fix", "warn");
    }
  }, 1000);

})();
