"""The web server. Python's standard library only."""
from __future__ import annotations

import argparse
import asyncio
import datetime
import hmac
import json
import mimetypes
import os
import re
import secrets
import socket
import ssl
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from socketserver import TCPServer
from urllib.parse import parse_qs, quote, unquote, urlparse

from . import assistant, audio_diag, cam_copilot, garage_db, maintenance, obd, vehicles
from .manual import Manual, cite, tokens

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
LOG_TYPES = ("scan", "repair", "maintenance", "event")
MAX_BODY = 8_000_000                       # allows up to 4.5 MB receipt photos/PDFs while stopping runaway requests
URGENCY = {"low": "safe", "medium": "soon", "high": "stop"}
AREAS = {"0": "fuel, air or emissions", "1": "fuel and air", "2": "fuel and air (injectors)", "3": "ignition or misfire", "4": "emissions (exhaust or fuel vapor)", "5": "speed, idle or electrical supply", "6": "engine computer",
         "7": "transmission", "8": "transmission", "9": "transmission"}
SYSTEMS = {"P": "engine or transmission", "C": "brakes, steering or suspension", "B": "body: airbags, locks, climate", "U": "wiring between the car's computers"}


class UserError(Exception):
    """The message is shown to the person as it is."""


def save_json(path, data):
    """Written beside the old file and swapped in, so a crash never leaves half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
    os.replace(tmp, path)


def read_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def load_codes(path=ROOT / "data" / "dtc_generic.json"):
    return {k: dict(v, urgency=URGENCY[v["severity"]]) for k, v in json.loads(path.read_text(encoding="utf-8"))["codes"].items()}


def about_code(c):
    """What the code itself tells you when the built-in list has no page for it."""
    maker = c[1] in "13" and not (c[0] == "P" and c[1] == "3" and c[2] in "456789ABCDEF")
    return dict(id=c, area=AREAS.get(c[2], SYSTEMS["P"]) if c[0] == "P" and c[1] in "02" else SYSTEMS[c[0]], maker=maker)


class Scanner:
    """The demo car, or a scanner on a cable. Bluetooth scanners are read by the browser instead."""
    IDLE = 60                              # stop asking the car when no page has looked for a minute

    def __init__(self, port="", baud=38400, keep=None):
        self.port, self.baud, self.keep, self.lock, self.run, self.seen = port, baud, keep, threading.Lock(), None, 0
        self.st = dict(state="idle")

    def start(self, demo):
        self.stop()
        if not demo and not self.port:
            raise UserError("No cable scanner is set up. Start with: python3 server.py --serial PORT")
        with self.lock:
            self.run = run = object()
            self.seen = time.monotonic()
            self.st = dict(state="connecting", demo=demo, scan=None, live=None, verdicts={}, message="")
        threading.Thread(target=self._work, args=(run, demo), daemon=True).start()

    def _set(self, run, **kw):
        with self.lock:
            if self.run is run:
                self.st.update(kw)
            return self.run is run

    def _work(self, run, demo):
        async def go():
            pipe = obd.DemoCar(.012) if demo else obd.SerialPipe(self.port, self.baud)
            try:
                elm = obd.Elm(pipe.ask)
                await elm.setup()
                full = await elm.full()
                full["demo"] = demo
                if self.keep and not demo:
                    self.keep(full)
                live = full["live"]
                self._set(run, state="live", scan=full, ready=obd.readiness(full["monitors"]), live=live, verdicts=obd.judge(live))
                while time.monotonic() - self.seen < self.IDLE:
                    await asyncio.sleep(1)
                    if self.run is not run:
                        return
                    live = await elm.live()
                    self._set(run, live=live, verdicts=obd.judge(live))
                self._set(run, state="idle")
            finally:
                if not demo:
                    pipe.close()
        try:
            asyncio.run(go())
        except obd.ScanError as e:
            self._set(run, state="error", message=str(e))
        except Exception as e:                             # a cable pulled out in the middle ends up here
            self._set(run, state="error", message="The scanner connection dropped (%s). Try again." % (str(e)[:120] or type(e).__name__))

    def stop(self):
        with self.lock:
            self.run = None
            if self.st.get("state") != "error":
                self.st["state"] = "idle"

    def state(self, looking=True):
        with self.lock:
            if looking:
                self.seen = time.monotonic()
            return json.loads(json.dumps(self.st))


class Garage:
    """The cars, and which one is open. Each car keeps its profile, log, receipts, last scan and manual index in my_data/."""

    def __init__(self, folder, data, want=""):
        self.root, self.data, self.lock, self.cars, self.manuals = Path(folder), Path(data), threading.RLock(), {}, {}
        self.settings = read_json(self.data / "settings.json", {})
        self.db = garage_db.GarageDB(self.data)
        self.want = want
        self._sync_folders_to_db()

    def _folder_ids(self):
        return [p.name for p in vehicles.folders(self.root)]

    def _sync_folders_to_db(self):
        with self.lock:
            for vid in self._folder_ids():
                if self.db.get_vehicle(vid) is None:
                    name = vehicles.pretty(vid)
                    mileage = 82450 if vid == "demo-pickup" else 0
                    year = 2021 if vid == "demo-pickup" else None
                    make = "Demo" if vid == "demo-pickup" else ""
                    model = "Pickup" if vid == "demo-pickup" else ""
                    trim = "V6 Crew Cab" if vid == "demo-pickup" else ""
                    engine = "3.5L V6" if vid == "demo-pickup" else ""
                    try:
                        c = vehicles.load(self.root / vid)
                        name = c["name"]
                    except vehicles.VehicleError:
                        pass
                    self.db.ensure_vehicle(vid, name, folder_id=vid, year=year, make=make, model=model, trim=trim, engine=engine, mileage=mileage)
                self.db.import_legacy_log(vid, self.data / vid / "log.json")

    def ids(self):
        self._sync_folders_to_db()
        fids = self._folder_ids()
        db_ids = [v["id"] for v in self.db.list_vehicles()]
        return list(dict.fromkeys(fids + db_ids))

    def current(self):
        ids = self.ids()
        if not ids:
            raise UserError("There is no car in the vehicles folder.")
        for pick in (self.want, self.settings.get("car")):
            if pick in ids:
                return pick
        own = [i for i in ids if i != "demo-pickup"]      # your own car opens by itself once it's there
        return own[0] if own else ids[0]

    def pick(self, vid):
        if vid not in self.ids():
            raise UserError("That car isn't in the garage any more.")
        self.want = ""
        self.set(car=vid)

    def set(self, **kw):
        with self.lock:
            self.settings.update(kw)
            save_json(self.data / "settings.json", self.settings)

    def _backing_folder(self, vid):
        if (self.root / vid).is_dir():
            return vid
        v = self.db.get_vehicle(vid)
        if v and v.get("folder_id") and (self.root / v["folder_id"]).is_dir():
            return v["folder_id"]
        return ""

    def car(self, vid=None):
        """Read again whenever a file in the folder changes, so editing vehicle.json only needs a page reload."""
        vid = vid or self.current()
        if vid not in self.ids():
            raise UserError("That car isn't in the garage any more.")
        backing = self._backing_folder(vid)
        profile = self.db.get_vehicle(vid)
        if not backing:
            name = profile["name"] if profile else vehicles.pretty(vid)
            about = " · ".join(x for x in [profile.get("engine", ""), profile.get("trim", "")] if x) if profile else ""
            return dict(id=vid, name=name, about=about, demo=False, model=None, stamp=0, parts=[], jobs=[], layers=[], objects=[], notes=[], note="")
        folder = self.root / backing
        sign = [(str(p), p.stat().st_mtime_ns, p.stat().st_size) for p in sorted(folder.rglob("*")) if p.suffix.lower() in (".json", ".glb", ".gltf", ".obj", ".fbx", ".stl", ".blend")]
        with self.lock:
            old = self.cars.get(backing)
            if not old or old[0] != sign:
                try:
                    old = (sign, vehicles.load(folder), "")
                except vehicles.VehicleError as e:
                    old = (sign, None, str(e))
                self.cars[backing] = old
        if not old[1]:
            raise UserError("%s: %s" % (backing, old[2]))
        c = dict(old[1])
        if profile and vid != backing:
            c["id"] = vid
            c["name"] = profile["name"]
            c["model_folder"] = backing
            meta = " · ".join(x for x in [profile.get("engine", ""), profile.get("trim", "")] if x)
            if meta:
                c["about"] = meta
        return c

    def manual(self, vid=None):
        vid = vid or self.current()
        backing = self._backing_folder(vid) or vid
        with self.lock:
            m = self.manuals.get(backing) or self.manuals.setdefault(backing, Manual(self.root / backing, self.data / backing / "manual_index.json"))
        m.refresh(wait=.6)                                 # a small manual is ready right away, a big one keeps reading in the background
        return m

    def file(self, name, vid=None):
        return self.data / (vid or self.current()) / name

    def list(self):
        out = []
        for vid in self.ids():
            row = dict(id=vid, name=vehicles.pretty(vid), parts=0, jobs=0, model=None, demo=False, notes=[], error="", manual=self.manual(vid).summary())
            try:
                c = self.car(vid)
                row.update(name=c["name"], parts=len(c["parts"]), jobs=len(c["jobs"]), model=c["model"], demo=c["demo"], notes=c["notes"])
            except UserError as e:
                row["error"] = str(e)
            out.append(row)
        return dict(cars=out, current=self.current(), folder=str(self.root))

    def vehicles_rich(self):
        """Full multi-vehicle garage payload with profiles, mileage, oil spec, alerts, and receipt counts."""
        base = self.list()
        rich = []
        for row in base["cars"]:
            vid = row["id"]
            prof = self.db.get_vehicle(vid) or self.db.ensure_vehicle(vid, row["name"], folder_id=self._backing_folder(vid))
            entries = self.db.list_entries(vid)
            sched = maintenance.compute_schedule(prof["mileage"], prof["oil_spec"], entries)
            rich.append(
                dict(
                    row,
                    year=prof["year"],
                    make=prof["make"],
                    model_name=prof["model"],
                    trim=prof["trim"],
                    engine=prof["engine"],
                    vin=prof["vin"],
                    plate=prof["plate"],
                    mileage=prof["mileage"],
                    mileage_source=prof["mileage_source"],
                    mileage_updated=prof["mileage_updated"],
                    oil_spec=prof["oil_spec"],
                    folder_id=prof["folder_id"],
                    alerts=sched["counts"],
                    log_count=len(entries),
                    receipt_count=self.db.receipt_count(vid),
                )
            )
        return dict(vehicles=rich, current=base["current"], folder=base["folder"], folders=self._folder_ids())


def log_read(path):
    d = read_json(path, dict(entries=[]))
    d["entries"].sort(key=lambda e: (e["date"], e.get("added", "")), reverse=True)
    return d


def log_add(path, e):
    try:
        date = datetime.date.fromisoformat(str(e.get("date", "")))
    except ValueError:
        raise UserError("Pick a date.")
    if date > datetime.date.today() + datetime.timedelta(days=1):      # a day of slack: the phone may be in another time zone
        raise UserError("That date hasn't happened yet.")
    if e.get("type") not in LOG_TYPES:
        raise UserError("Pick what kind of entry this is.")
    typed, title, notes = str(e.get("codes") or ""), str(e.get("title") or "").strip(), str(e.get("notes") or "").strip()
    codes = assistant.codes_in(typed)
    if typed.strip() and not codes:                        # never drop what was typed
        notes = (notes + "\nCode as typed: " + typed.strip()).strip()
    title = title or ("Scan: " + (", ".join(codes) or "no codes") if e["type"] == "scan" else "")
    if not title:
        raise UserError("Say what you did, in a few words.")
    miles = str(e.get("miles") or "").replace(",", "").strip()
    if miles and not re.fullmatch(r"\d{1,7}", miles):
        raise UserError("Miles should be just a number, like 63500.")
    d = log_read(path)
    d["entries"].append(dict(id=secrets.token_hex(6), date=date.isoformat(), miles=int(miles) if miles else None, type=e["type"], title=title, notes=notes, codes=codes, added=datetime.datetime.now().isoformat(timespec="seconds")))
    save_json(path, d)


class Handler(BaseHTTPRequestHandler):
    server_version, sys_version = "SparkAuto", ""
    timeout = 60                           # seconds a line may sit there without a word

    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json", extra=(), cache="no-store"):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        for k, v in (("Content-Type", ctype + ("; charset=utf-8" if ctype.startswith(("text/", "application/j")) and "charset=" not in ctype else "")), ("Content-Length", str(len(body))), ("Cache-Control", cache), ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer"),
                     ("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' blob:; connect-src 'self' blob: data:; frame-ancestors 'none'"), *extra):
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def allowed(self, url):
        """This computer gets straight in, under its own name only. Anything else on the network needs the key that --lan prints."""
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
        if self.client_address[0] in ("127.0.0.1", "::1") and host in ("127.0.0.1", "localhost", "[::1]"):
            return True
        if not self.server.key:
            return False
        cookie = re.search(r"(?:^|;)\s*auto_key=([^;]*)", self.headers.get("Cookie") or "")
        given = (parse_qs(url.query).get("key") or [""])[0] or (cookie.group(1).strip() if cookie else "")
        return hmac.compare_digest(given.encode(), self.server.key.encode())

    def safely(self, work):
        """A bug shows up as an error on the page and one line here, not as a dropped line and a page of text."""
        try:
            urlparse(self.path)
        except ValueError:
            return self.send(400, dict(error="Bad request."))
        try:
            work()
        except OSError as e:                               # the browser went away, or a file can't be read
            self.close_connection = True
            if not isinstance(e, (ConnectionError, TimeoutError, ssl.SSLError)):
                print("Error in %s: %s" % (self.path.split("?")[0], e), file=sys.stderr, flush=True)
        except Exception as e:
            print("Error in %s: %r" % (self.path.split("?")[0], e), file=sys.stderr, flush=True)
            self.send(500, dict(error="Something went wrong inside Spark Auto (%s)." % type(e).__name__))

    def do_GET(self):
        self.safely(self.get)

    do_HEAD = do_GET

    def do_POST(self):
        self.safely(self.post)

    def _start_payload(self):
        s = self.server
        car = s.garage.car()
        vid = car["id"]
        prof = s.garage.db.get_vehicle(vid)
        model_folder = car.get("model_folder") or vid
        car_out = dict({k: v for k, v in car.items() if k != "objects"}, url="/model/%s/%d.glb" % (quote(model_folder), car["stamp"]) if car["model"] else None, objects=car["objects"])
        if prof:
            car_out["profile"] = prof
        return dict(car=car_out,
                    codes=[dict(id=k, title=v["title"], urgency=v["urgency"]) for k, v in s.codes.items()],
                    cmds=dict(init=obd.INIT, wake=obd.WAKE, full=obd.FULL_CMDS, live=obd.LIVE_CMDS),
                    serial=bool(s.scanner.port))

    def get(self):
        url, s = urlparse(self.path), self.server
        if not self.allowed(url):
            return self.send(403, b"Open the full link that Spark Auto printed when it started. It ends in ?key=...", "text/plain")
        p, q = unquote(url.path), {k: v[0] for k, v in parse_qs(url.query).items()}
        try:
            if p == "/":
                key = q.get("key")
                return self.file(WEB, "index.html", [("Set-Cookie", "auto_key=%s; HttpOnly; SameSite=Strict; Path=/; Max-Age=31536000" % s.key)] if key and s.key else [])
            if p.startswith("/static/"):
                return self.file(WEB, p[8:])
            if p.startswith("/model/"):
                car = s.garage.car(p[7:].split("/")[0])
                backing = car.get("model_folder") or car["id"]
                return self.file(s.garage.root / backing, car["model"] or "", cache="private, max-age=31536000, immutable")
            if p == "/api/start":
                return self.send(200, self._start_payload())
            if p == "/api/garage":
                return self.send(200, s.garage.list())
            if p == "/api/vehicles":
                return self.send(200, s.garage.vehicles_rich())
            if p == "/api/maintenance":
                vid = q.get("vehicle_id") or s.garage.current()
                prof = s.garage.db.get_vehicle(vid)
                if not prof:
                    raise UserError("Vehicle not found.")
                entries = s.garage.db.list_entries(vid)
                sched = maintenance.compute_schedule(prof["mileage"], prof["oil_spec"], entries)
                return self.send(200, dict(vehicle=prof, **sched))
            if p == "/api/audio/profiles":
                return self.send(200, dict(profiles=audio_diag.SIGNATURES, disclaimer=audio_diag.DISCLAIMER))
            if p == "/api/copilot/info":
                return self.send(200, dict(orientations=list(cam_copilot.WRENCH_ORIENTATIONS.values()), modes=list(cam_copilot.MULTIMETER_MODES.values()), local_note=cam_copilot.LOCAL_NOTE))
            if p.startswith("/api/receipts/"):
                rid = p[len("/api/receipts/"):].strip("/")
                got = s.garage.db.get_receipt_file(rid)
                if not got:
                    return self.send(404, dict(error="Receipt not found."))
                raw, mime, fname = got
                disp = 'inline; filename="%s"' % fname.replace('"', "")
                return self.send(200, raw, mime, extra=[("Content-Disposition", disp)], cache="private, max-age=86400")
            if p == "/api/export":
                vid = q.get("vehicle_id") or s.garage.current()
                fmt = "html" if q.get("format") == "html" else "json"
                raw, ctype, fname = s.garage.db.export_history(vid, fmt)
                return self.send(200, raw, ctype, extra=[("Content-Disposition", 'attachment; filename="%s"' % fname)])
            if p == "/api/ai":
                return self.send(200, s.brain.status("fresh" in q))
            if p == "/api/lookup":
                return self.send(200, self.lookup(q.get("q", "").strip()))
            if p == "/api/code":
                return self.send(200, self.code_page(q.get("id", "").strip().upper()))
            if p == "/api/pages":
                return self.send(200, dict(pages=self.pages(q.get("q", ""), 3)))
            if p == "/api/log":
                vid = q.get("vehicle_id") or s.garage.current()
                entries = s.garage.db.list_entries(None if vid == "all" else vid, kind=q.get("type", ""), query=q.get("q", ""))
                return self.send(200, dict(entries=entries, vehicle_id=vid))
            if p == "/api/scan":
                return self.send(200, s.scanner.state())
            if p == "/api/my-codes":
                return self.send(200, self.my_codes())
        except UserError as e:
            return self.send(400, dict(error=str(e)))
        self.send(404, dict(error="Not found."))

    def file(self, root, name, extra=(), cache="no-cache"):
        if "\0" in name or len(name) > 1000:             # no file can have such a name
            return self.send(404, dict(error="Not found."))
        path = (Path(root) / name).resolve()
        if Path(root).resolve() not in path.parents or not path.is_file():
            return self.send(404, dict(error="Not found."))
        ctype = {".glb": "model/gltf-binary", ".js": "text/javascript", ".webmanifest": "application/manifest+json"}.get(path.suffix) or mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        self.send(200, path.read_bytes(), ctype, extra, cache)

    # ---------- pages ----------
    def pages(self, q, n):
        return [dict(where=cite(h), text=h["text"]) for h in self.server.garage.manual().search(q, n)] if q.strip() else []

    def lookup(self, q):
        s, car = self.server, self.server.garage.car()
        codes = assistant.codes_in(q)
        if re.fullmatch(r"\d{4}", q) and q[0] in "0123":   # "0441" typed without its letter
            codes = ["P" + q]
        want = set(tokens(q))
        hit = lambda text: sum(any(t.startswith(w) for t in tokens(text)) for w in want)
        rank = lambda rows, text: [r for n, _, r in sorted(((hit(text(r)), -i, r) for i, r in enumerate(rows)), key=lambda x: x[:2], reverse=True) if n and n >= len(want) * .6] if want and not codes else []
        near = [dict(id=k, **v) for k, v in s.codes.items() if codes and k not in codes and k[:4] == codes[0][:4]]
        return dict(query=q, codes=[dict(id=c, **s.codes[c]) if c in s.codes else about_code(c) for c in codes], near=[dict(id=c["id"], title=c["title"], urgency=c["urgency"]) for c in near[:6]],
                    found=[dict(id=c["id"], title=c["title"], urgency=c["urgency"]) for c in rank([dict(id=k, **v) for k, v in s.codes.items()], lambda c: c["title"])[:8]],
                    parts=[p["id"] for p in rank(car["parts"], lambda p: p["name"] + " " + " ".join(p["words"]))[:8]], jobs=[j["id"] for j in rank(car["jobs"], lambda j: j["title"] + " " + " ".join(j["words"]))[:5]], pages=self.pages(q, 4))

    def code_page(self, c):
        s, car = self.server, self.server.garage.car()
        if not assistant.codes_in(c):
            raise UserError("That isn't a trouble code. They look like P0441.")
        e = s.codes.get(c)
        parts = vehicles.code_parts(car, c)
        base = dict(id=c, known=True, title=e["title"], meaning=e["meaning"], check_first=e["check_first"], urgency=e["urgency"], drive=assistant.DRIVE[e["urgency"]]) if e else dict(about_code(c), known=False)
        return dict(base, parts=parts, jobs=[j["id"] for j in car["jobs"] if c in j["codes"]], pages=self.pages(" ".join([c, e["title"] if e else ""]), 3))

    def scan_now(self):
        """What's on the screen now, or else the last real scan of this car."""
        st = self.server.scanner.state(False)
        web = self.server.web_scan
        if st.get("scan") and (st["state"] == "live" or st["demo"]):
            return dict(st["scan"], live=st["live"])
        return web or read_json(self.server.garage.file("last_scan.json"), None)

    def my_codes(self):
        car, scan = self.server.garage.car(), self.scan_now()
        out = []
        for kind, l in ((scan or {}).get("codes") or {}).items():
            for c in l or []:
                old = next((r for r in out if r["code"] == c), None)
                if old:
                    old["kinds"].append(kind)
                else:
                    e = self.server.codes.get(c)
                    out.append(dict(code=c, title=e["title"] if e else "Not in the built-in list", urgency=e["urgency"] if e else "", level="now" if kind == "stored" else "past", kinds=[kind], parts=vehicles.code_parts(car, c)[:3]))
        return dict(codes=out, scanned=bool(scan), demo=bool(scan and scan.get("demo")), when=(scan or {}).get("when"))

    def keep_scan(self, scan):
        self.server.web_scan = scan
        save_json(self.server.garage.file("last_scan.json"), dict(scan, when=datetime.datetime.now().isoformat(timespec="minutes")))
        # Auto-sync OBD-II PID 0xA6 odometer into active vehicle mileage when reported
        if scan.get("odometer_mi") and not scan.get("demo"):
            try:
                self.server.garage.db.update_mileage(self.server.garage.current(), scan["odometer_mi"], source="obd_0xA6")
            except ValueError:
                pass

    def chat(self, body):
        """The answer as it's written: one event per line, so words show up as they arrive."""
        s = self.server
        entries = s.garage.db.list_entries(s.garage.current())
        turn = s.assistant.ask(body, s.garage.car(), s.garage.manual(), self.scan_now(), entries)
        first = next(turn)                                 # a bad question fails here, as a normal error, before the stream starts
        self.send_response(200)
        for k, v in (("Content-Type", "text/event-stream; charset=utf-8"), ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"), ("Connection", "close")):
            self.send_header(k, v)
        self.end_headers()
        self.close_connection = True
        try:
            self.event(first)
            for ev in turn:
                self.event(ev)
        except (BrokenPipeError, ConnectionError):
            turn.close()                                   # the page went away: stop asking the model too

    def event(self, ev):
        self.wfile.write(b"data: " + json.dumps(ev, ensure_ascii=False).encode() + b"\n\n")
        self.wfile.flush()

    def post(self):
        url, s, origin = urlparse(self.path), self.server, self.headers.get("Origin")
        size = self.headers.get("Content-Length") or "0"
        if not self.allowed(url) or (origin and urlparse(origin).netloc != self.headers.get("Host")):
            self.close_connection = True
            return self.send(403, dict(error="Not allowed."))
        if not size.isdigit() or int(size) > MAX_BODY or not (self.headers.get("Content-Type") or "").startswith("application/json"):
            self.close_connection = True
            return self.send(400, dict(error="Bad request."))
        try:
            body = json.loads(self.rfile.read(int(size)) or b"{}")
            if not isinstance(body, dict):
                raise ValueError
            json.dumps(body, ensure_ascii=False).encode()  # half an emoji can't be saved or sent back, so it stops here
        except (ValueError, RecursionError):
            return self.send(400, dict(error="Bad request."))
        try:
            if url.path == "/api/chat":
                return self.chat(body)
            if url.path == "/api/decode":
                r = obd.decode_answers(body.get("answers"))
                if r["scan"]:
                    self.keep_scan(dict(r["scan"], demo=False))
                    s.scanner.st = dict(state="idle")      # a real scan replaces a demo one
                elif s.web_scan:
                    s.web_scan["live"] = r["live"]
                return self.send(200, r)
            if url.path == "/api/scan/start":
                s.scanner.keep = self.keep_scan
                s.scanner.start(bool(body.get("demo")))
                return self.send(200, s.scanner.state())
            if url.path == "/api/scan/stop":
                s.scanner.stop()
                return self.send(200, s.scanner.state())
            if url.path == "/api/log":
                vid = str(body.get("vehicle_id") or s.garage.current())
                with s.garage.lock:
                    entry = s.garage.db.add_entry(vid, body)
                    # Keep legacy log.json mirrored for simple file inspection
                    save_json(s.garage.file("log.json", vid), dict(entries=s.garage.db.list_entries(vid)))
                return self.send(200, dict(ok=True, entry=entry))
            if url.path == "/api/receipts":
                vid = str(body.get("vehicle_id") or s.garage.current())
                entry_id = str(body.get("entry_id") or "").strip()
                if not entry_id:
                    raise UserError("Pick a service log entry to attach the receipt to.")
                rec = s.garage.db.add_receipt(vid, entry_id, body)
                return self.send(200, dict(ok=True, receipt=rec))
            if url.path == "/api/vehicles":
                v = s.garage.db.upsert_vehicle(body)
                if body.get("select"):
                    s.garage.pick(v["id"])
                    s.scanner.stop()
                    s.scanner.st, s.web_scan = dict(state="idle"), None
                return self.send(200, dict(ok=True, vehicle=v))
            if url.path in ("/api/car", "/api/vehicles/select"):
                s.garage.pick(str(body.get("id") or ""))
                s.scanner.stop()
                s.scanner.st, s.web_scan = dict(state="idle"), None      # one car's codes never show up on another
                return self.send(200, dict(ok=True, start=self._start_payload()))
            if url.path == "/api/vehicles/mileage":
                vid = str(body.get("vehicle_id") or s.garage.current())
                src = str(body.get("source") or "manual")
                v = s.garage.db.update_mileage(vid, body.get("mileage"), source=src)
                entries = s.garage.db.list_entries(vid)
                sched = maintenance.compute_schedule(v["mileage"], v["oil_spec"], entries)
                return self.send(200, dict(ok=True, vehicle=v, **sched))
            if url.path == "/api/maintenance/oil":
                vid = str(body.get("vehicle_id") or s.garage.current())
                v = s.garage.db.update_oil_spec(vid, body)
                entries = s.garage.db.list_entries(vid)
                sched = maintenance.compute_schedule(v["mileage"], v["oil_spec"], entries)
                return self.send(200, dict(ok=True, vehicle=v, **sched))
            if url.path == "/api/maintenance/complete":
                vid = str(body.get("vehicle_id") or s.garage.current())
                prof = s.garage.db.get_vehicle(vid)
                if not prof:
                    raise UserError("Vehicle not found.")
                item_id = str(body.get("item_id") or "")
                item = next((x for x in maintenance.FACTORY_SCHEDULE if x["id"] == item_id), None)
                if not item:
                    raise UserError("Unknown maintenance item.")
                entry = s.garage.db.add_entry(
                    vid,
                    dict(
                        date=str(body.get("date") or datetime.date.today().isoformat()),
                        miles=body.get("miles") if body.get("miles") not in (None, "") else prof["mileage"],
                        type="maintenance",
                        category=item["category"],
                        title=str(body.get("title") or item["name"]),
                        shop=str(body.get("shop") or "DIY"),
                        cost_usd=body.get("cost_usd"),
                        notes=str(body.get("notes") or f"Completed {item['name']}."),
                    ),
                )
                prof = s.garage.db.get_vehicle(vid)
                entries = s.garage.db.list_entries(vid)
                sched = maintenance.compute_schedule(prof["mileage"], prof["oil_spec"], entries)
                return self.send(200, dict(ok=True, entry=entry, vehicle=prof, **sched))
            if url.path == "/api/audio/analyze":
                return self.send(200, audio_diag.analyze_request(body))
            if url.path == "/api/copilot/wrench":
                return self.send(
                    200,
                    cam_copilot.wrench_direction(
                        orientation=str(body.get("orientation") or "facing"),
                        left_hand=bool(body.get("left_hand")),
                        goal=str(body.get("goal") or "loosen"),
                        handle_clock=int(body.get("handle_clock") or 12),
                        frame_b64=str(body.get("frame_b64") or ""),
                    ),
                )
            if url.path == "/api/copilot/multimeter":
                return self.send(
                    200,
                    cam_copilot.multimeter_coach(
                        mode=str(body.get("mode") or "dc_v"),
                        reading=str(body.get("reading") or ""),
                        target=str(body.get("target") or "battery"),
                        red_jack_actual=str(body.get("red_jack_actual") or ""),
                        black_jack_actual=str(body.get("black_jack_actual") or "COM"),
                        frame_b64=str(body.get("frame_b64") or ""),
                    ),
                )
            if url.path == "/api/ai":
                s.brain.pick = str(body.get("model") or "")
                s.garage.set(model=s.brain.pick)
                return self.send(200, s.brain.status())
        except (UserError, ValueError, obd.ScanError, assistant.Unclear) as e:
            return self.send(400, dict(error=str(e)))
        self.send(404, dict(error="Not found."))


class Server(ThreadingHTTPServer):
    daemon_threads, request_queue_size = True, 128
    allow_reuse_address = sys.platform != "win32"             # on Windows this would let two programs share a port

    def server_bind(self):
        TCPServer.server_bind(self)                          # the usual one also asks the network for this computer's name, which took 35 seconds on a Mac
        self.server_name, self.server_port = "localhost", self.server_address[1]

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], OSError):     # a cut line is everyday business, not worth a page of text
            super().handle_error(request, client_address)


def make_server(port=0, lan=False, folder=ROOT / "vehicles", data=ROOT / "my_data", car="", brain=None, serial="", baud=38400):
    srv = Server(("0.0.0.0" if lan else "127.0.0.1", port), Handler)
    srv.garage, srv.codes, srv.brain, srv.web_scan = Garage(folder, data, car), load_codes(), brain or assistant.from_env(), None
    srv.brain.pick = srv.garage.settings.get("model", "")
    srv.assistant, srv.scanner, srv.key = assistant.Assistant(srv.codes, srv.brain, json.loads((ROOT / "data" / "symptoms.json").read_text(encoding="utf-8"))["symptoms"]), Scanner(serial, baud), ""
    if lan:                                                # the same key every start, so a page saved on the phone keeps working
        srv.key = srv.garage.settings.get("key") or secrets.token_urlsafe(12)
        srv.garage.set(key=srv.key)
    return srv


def lan_address():
    """This computer's address on the home network. Nothing is sent: a UDP 'connect' only picks the network card."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


def main(argv=None):
    ap = argparse.ArgumentParser(prog="server.py", description="Spark Auto: multi-vehicle 3D garage, OBD-II reader, acoustic & camera co-pilot, maintenance alerts and local receipt vault.")
    ap.add_argument("--port", type=int, default=int(os.environ.get("SPARK_AUTO_PORT", 8321)))
    ap.add_argument("--car", default="", help="folder name in vehicles/ to open")
    ap.add_argument("--lan", action="store_true", help="let other devices on your network open it, with the key it prints")
    ap.add_argument("--serial", default="", metavar="PORT", help="a USB or classic Bluetooth scanner, like /dev/ttyUSB0 or COM5")
    ap.add_argument("--baud", type=int, default=38400)
    ap.add_argument("--cert", help="certificate file (PEM) for https, which phones need for Bluetooth")
    ap.add_argument("--cert-key", help="its private key file (PEM)")
    a = ap.parse_args(argv)
    if a.car and not (ROOT / "vehicles" / a.car).is_dir():
        sys.exit("There is no vehicles/%s folder." % a.car)
    try:
        srv = make_server(a.port, a.lan, car=a.car, serial=a.serial, baud=a.baud)
    except OSError as e:
        sys.exit("Port %d is busy (%s). Try: python3 server.py --port %d" % (a.port, e.strerror, a.port + 1 if a.port < 65535 else 8321))
    except OverflowError:
        sys.exit("There is no port %d, they go up to 65535. Try: python3 server.py --port 8322" % a.port)
    web = "http"
    if a.cert:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(a.cert, a.cert_key)
        srv.socket, web = ctx.wrap_socket(srv.socket, server_side=True, do_handshake_on_connect=False), "https"
    print("\n  Spark Auto is running:  %s://localhost:%d\n" % (web, srv.server_port))
    if a.lan:
        name = socket.gethostname()                        # a certificate is for a name; without one, the number works on every network
        print("  From another device:    %s://%s:%d/?key=%s\n" % (web, (name if "." in name else name + ".local") if a.cert else lan_address(), srv.server_port, srv.key))
    print("  Ctrl-C stops it.", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print()
