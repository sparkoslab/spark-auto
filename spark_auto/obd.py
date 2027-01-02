"""Talks to any ELM327-style OBD-II adapter and turns its answers into plain numbers. READ-ONLY: it never clears codes or writes to the car.

The browser (Web Bluetooth), a serial port and the demo car all hand over the same raw adapter text, so all three go through this one decoder.
It understands CAN with short and long headers and the older protocols (J1850, ISO 9141, KWP2000), one control unit or several.
"""
import asyncio
import re
import time

INIT = ("ATZ", "ATE0", "ATL0", "ATS1", "ATH1", "ATSP0")      # headers on, so answers from two computers never get mixed. SP0: find the car's protocol by itself
WAKE = "0100"                                                 # the first question makes the adapter search for the protocol, which can take a while
DTC_MODES = {"stored": ("03", 0x43), "pending": ("07", 0x47), "permanent": ("0A", 0x4A)}
ADAPTER_ERRORS = ("UNABLE TO CONNECT", "CAN ERROR", "BUS INIT: ERROR", "BUS INIT: ...ERROR", "BUS ERROR", "BUFFER FULL", "STOPPED", "FB ERROR", "DATA ERROR", "LV RESET", "ERR9", "BUS BUSY", "ACT ALERT")
CUT = "The car's answer was cut short. Scan again."
SILENT = "The car did not answer. Turn the key to ON and try again."


class ScanError(Exception):
    """The message is shown to the person as it is, so keep it plain."""


# ---------- decoding ----------
def decode_dtc(b1, b2):
    return "PCBU"[b1 >> 6] + "%X%X%X%X" % ((b1 >> 4) & 3, b1 & 15, b2 >> 4, b2 & 15)


HEX = r"((?:[0-9A-F]{2}\s*)+)$"
CAN = re.compile(r"^(7E[89A-F]|18\s?DA\s?F1\s?[0-9A-F]{2})\s*" + HEX)          # short and long CAN headers
OLD = re.compile(r"^(48\s?6B\s?[0-9A-F]{2}|[8C][0-9A-F]\s?F1\s?[0-9A-F]{2})\s*" + HEX)      # J1850 and ISO 9141, then KWP2000. A checksum ends the line


def messages(raw):
    """Adapter text -> list of whole payloads (lists of numbers). Spaces or none, headers on or off, one line or many."""
    out, multi, plain_len, plain = [], {}, None, []

    def flush():
        nonlocal plain_len, plain
        if plain_len is not None:
            if len(plain) < plain_len:
                raise ScanError(CUT)
            out.append(plain[:plain_len])
        plain_len, plain = None, []

    for line in re.split(r"[\r\n>]+", raw.upper()):
        line = re.sub(r"SEARCHING\.*|BUS INIT: ?\.*OK", "", line.replace("\x00", "")).strip()
        if not line:
            continue
        m = re.match(r"^([0-9A-F]):\s*" + HEX, line)
        if m:                                              # headers off, long answer: "0: 43 04 ..."
            plain += bytes.fromhex(m.group(2))
            continue
        if re.match(r"^[0-9A-F]{3}$", line):               # headers off, length of a long answer: "00A"
            flush()
            plain_len = int(line, 16)
            continue
        flush()
        m = CAN.match(line)
        if m:
            hdr, d = m.group(1).replace(" ", ""), list(bytes.fromhex(m.group(2)))
            kind = d[0] >> 4
            if kind == 0:
                out.append(d[1:1 + (d[0] & 15)])
            elif kind == 1 and len(d) > 1:
                multi[hdr] = [((d[0] & 15) << 8) | d[1], d[2:]]
            elif kind == 2 and hdr in multi:
                multi[hdr][1] += d[1:]
                if len(multi[hdr][1]) >= multi[hdr][0]:
                    n, body = multi.pop(hdr)
                    out.append(body[:n])
            continue
        m = OLD.match(line)
        if m:
            out.append(list(bytes.fromhex(m.group(2)))[:-1])
            continue
        if re.match("^" + HEX, line):
            out.append(list(bytes.fromhex(line)))
    flush()
    if multi:
        raise ScanError(CUT)
    return out


def check_adapter(raw):
    up = raw.upper()
    if up.strip(" \r\n>") == "?":
        raise ScanError("The scanner did not understand a command.")
    for e in ADAPTER_ERRORS:
        if e in up:
            raise ScanError("The scanner could not talk to the car (%s). Turn the key to ON and try again." % e.lower())


def parse_dtcs(raw, reply=0x43):
    """List of codes. [] means the car answered "none". No usable answer raises ScanError: silence is not "no codes"."""
    check_adapter(raw)
    codes, answered = [], False
    for p in messages(raw):
        if not p or p[0] != reply:
            continue
        answered, body = True, p[1:]
        if not body:
            raise ScanError(CUT)
        if len(body) % 2:                                  # CAN: the first number says how many codes follow. Older cars pad each line to three codes
            count, body = body[0], body[1:]
            if len(body) < count * 2:
                raise ScanError(CUT)
            body = body[:count * 2]
        for i in range(0, len(body) - 1, 2):
            if body[i] or body[i + 1]:
                c = decode_dtc(body[i], body[i + 1])
                if c not in codes:
                    codes.append(c)
    if not answered:
        raise ScanError(SILENT)
    return codes


def pid_bytes(raw, pid, frozen=False):
    """The data after "41 PID", or after "42 PID 00" for a number the car froze when a code set."""
    for p in messages(raw):
        if len(p) > 2 + frozen and p[0] == (0x42 if frozen else 0x41) and p[1] == pid:
            return p[2 + frozen:]
    return None


def c_to_f(c):
    return c * 9 / 5 + 32


def trim(b):
    return round((b[0] - 128) * 100 / 128, 1)


pct = lambda b: round(b[0] * 100 / 255)
word = lambda b: b[0] * 256 + b[1]
# number -> (key, label, unit, bytes needed, formula)
PIDS = {
    0x0C: ("rpm", "Engine speed", "rpm", 2, lambda b: round(word(b) / 4)),
    0x05: ("coolant_f", "Coolant", "°F", 1, lambda b: round(c_to_f(b[0] - 40))),
    0x42: ("battery_v", "Battery", "V", 2, lambda b: round(word(b) / 1000, 2)),
    0x06: ("stft1", "Fuel trim now, bank 1", "%", 1, trim),
    0x07: ("ltft1", "Fuel trim learned, bank 1", "%", 1, trim),
    0x08: ("stft2", "Fuel trim now, bank 2", "%", 1, trim),
    0x09: ("ltft2", "Fuel trim learned, bank 2", "%", 1, trim),
    0x0D: ("speed_mph", "Speed", "mph", 1, lambda b: round(b[0] * 0.621371)),
    0x2E: ("purge_pct", "Purge valve command", "%", 1, pct),
    0x04: ("load_pct", "Engine load", "%", 1, pct),
    0x10: ("maf_gs", "Air going in", "g/s", 2, lambda b: round(word(b) / 100, 1)),
    0x0F: ("intake_f", "Intake air", "°F", 1, lambda b: round(c_to_f(b[0] - 40))),
    0x0E: ("timing_deg", "Timing advance", "°", 1, lambda b: round(b[0] / 2 - 64, 1)),
    0x11: ("throttle_pct", "Throttle", "%", 1, pct),
    0x34: ("af1", "Front exhaust sensor, bank 1", "λ", 2, lambda b: round(word(b) / 32768, 2)),
    0x38: ("af2", "Front exhaust sensor, bank 2", "λ", 2, lambda b: round(word(b) / 32768, 2)),
    0x15: ("o2r1", "Rear exhaust sensor, bank 1", "V", 1, lambda b: round(b[0] / 200, 2)),
    0x19: ("o2r2", "Rear exhaust sensor, bank 2", "V", 1, lambda b: round(b[0] / 200, 2)),
    0x2F: ("fuel_pct", "Fuel in the tank", "%", 1, pct),
}
FROZEN = (0x0C, 0x0D, 0x05, 0x04, 0x06, 0x07, 0x08, 0x09, 0x10, 0x0F, 0x0E, 0x11, 0x2E, 0x42)      # what to read from the freeze frame
EXTRA = {
    0x21: ("miles_with_light", "Miles driven with the light on", "mi", 2, lambda b: round(word(b) * 0.621371)),
    0x31: ("miles_since_clear", "Miles since codes were cleared", "mi", 2, lambda b: round(word(b) * 0.621371)),
    0xA6: ("odometer_mi", "Odometer (OBD-II PID 0xA6)", "mi", 4, lambda b: round(((b[0] << 24) | (b[1] << 16) | (b[2] << 8) | b[3]) / 10 * 0.621371)),
}
MONITORS = (("catalyst", "Catalytic converter", 0), ("heated_catalyst", "Heated catalytic converter", 1), ("evap", "EVAP (fuel vapor)", 2), ("air_pump", "Air pump", 3),
            ("o2", "Exhaust sensors", 5), ("o2_heater", "Exhaust sensor heaters", 6), ("egr_vvt", "EGR / valve timing", 7))
UNIT = {k: (label, unit) for k, label, unit, *_ in PIDS.values()}
VOLTS = "ATRV"                                                # the adapter's own voltmeter, for cars that don't report battery voltage


def decode_pid(raw, pid):
    _, _, _, need, fn = {**PIDS, **EXTRA}[pid]
    b = pid_bytes(raw, pid)
    return fn(b) if b and len(b) >= need else None


def decode_volts(raw):
    m = re.search(r"\b(\d{1,2}\.\d)\s*V", raw.upper())
    return float(m.group(1)) if m and 5 < float(m.group(1)) < 20 else None


def decode_freeze(answers):
    """The numbers the car saved at the moment a code set. answers: command -> raw text. None when nothing is saved."""
    b = pid_bytes(answers.get("020200", ""), 0x02, True)
    if not b or len(b) < 2 or not (b[0] or b[1]):
        return None
    rows = []
    for pid in FROZEN:
        key, label, unit, need, fn = PIDS[pid]
        d = pid_bytes(answers.get("02%02X00" % pid, ""), pid, True)
        if d and len(d) >= need:
            rows.append(dict(key=key, name=label, value=fn(d), unit=unit))
    return dict(code=decode_dtc(b[0], b[1]), values=rows)


def decode_monitors(raw):
    b = pid_bytes(raw, 0x01)
    if not b or len(b) < 4:
        return None
    a, b1, c, d = b[:4]
    tests = [dict(key=k, name=n, supported=bool(b1 >> i & 1), complete=not (b1 >> (i + 4) & 1))
             for i, (k, n) in enumerate((("misfire", "Misfire"), ("fuel", "Fuel system"), ("parts", "Sensors and parts")))]
    if not b1 >> 3 & 1:                                    # diesels use these bits for other tests, so they are left out there
        tests += [dict(key=k, name=n, supported=bool(c >> i & 1), complete=not (d >> i & 1)) for k, n, i in MONITORS]
    return dict(check_engine_light=bool(a & 0x80), code_count=a & 0x7F, tests=[t for t in tests if t["supported"]])


# ---------- plain-English readings ----------
def judge(live):
    """One short verdict per live number. General limits for a 12-volt gas car, not one maker's spec."""
    out, run = {}, (live.get("rpm") or 0) > 400
    v = live.get("battery_v")
    if v is not None:
        if run:
            out["battery_v"] = ("good", "Charging fine") if 13.2 <= v <= 15 else ("watch", "A bit low: smart charging or a weak alternator") if 12.6 <= v < 13.2 else ("bad", "Too low: battery or alternator" if v < 12.6 else "Too high: alternator")
        else:
            out["battery_v"] = ("good", "Battery full") if v >= 12.5 else ("watch", "Battery part-charged") if v >= 12.1 else ("bad", "Battery weak: charge and test")
    t = live.get("coolant_f")
    if t is not None:
        out["coolant_f"] = ("bad", "Overheating: stop and shut it off") if t >= 248 else ("watch", "Hotter than normal") if t >= 230 else ("good", "Warmed up") if t >= 170 else ("info", "Still warming up")
    for k in ("ltft1", "ltft2", "stft1", "stft2"):
        x = live.get(k)
        if x is not None:
            big = abs(x) > (10 if k[0] == "l" else 20)
            out[k] = ("watch", "Adding a lot of fuel: air leak?" if x > 0 else "Pulling fuel out: too rich") if big else ("good", "Normal")
    for k in ("af1", "af2"):
        x = live.get(k)
        if x is not None and run:
            out[k] = ("info", "Near 1.00 is right") if abs(x - 1) <= .05 else ("info", "Lean right now" if x > 1 else "Rich right now")
    x = live.get("fuel_pct")
    if x is not None and x < 15:
        out["fuel_pct"] = ("watch", "Low")
    return {k: dict(level=a, text=b) for k, (a, b) in out.items()}


def readiness(m):
    """Would it pass a plug-in smog check? The usual US rule for 2001 and newer: light off, no more than one self-test unfinished."""
    if not m:
        return None
    left = [t["name"] for t in m["tests"] if not t["complete"]]
    if m["check_engine_light"]:
        return dict(level="bad", title="Not ready: check engine light is on", text="Fix the code first, then let the self-tests finish.", left=left)
    if len(left) > 1:
        return dict(level="watch", title="Not ready yet: %d self-tests left" % len(left), text="Keep driving normally. Clearing codes or a dead battery starts these over.", left=left)
    return dict(level="good", title="Ready for inspection", text="One unfinished test is usually allowed on a 2001 or newer car. States differ." if left else "The light is off and every self-test is done.", left=left)


# ---------- talking to the adapter ----------
class Elm:
    def __init__(self, ask):
        self.ask = ask                                     # async (command, timeout) -> raw text up to the '>' prompt
        self.skip = set()                                  # numbers this car said it doesn't report, so they aren't asked for again

    async def setup(self):
        for c in INIT:
            r = (await self.ask(c, 6)).upper()
            if c == "ATZ" and "ELM" not in r and "OBD" not in r and "STN" not in r:
                raise ScanError("That device isn't an OBD-II scanner.")
            if c == "ATSP0" and "OK" not in r:
                raise ScanError("The scanner did not start up right. Unplug it, wait 10 seconds, plug it back in.")
        check_adapter(await self.ask(WAKE, 15))

    async def live(self):
        out = {}
        for pid, (key, *_rest) in PIDS.items():
            raw = "" if pid in self.skip else await self.ask("01%02X" % pid, 6)
            out[key] = decode_pid(raw, pid)
            if "NO DATA" in raw.upper():
                self.skip.add(pid)
        if all(v is None for v in out.values()):
            self.skip.clear()
            raise ScanError(SILENT)
        if out["battery_v"] is None:
            out["battery_v"] = decode_volts(await self.ask(VOLTS, 6))
        return out

    async def freeze(self):
        got = {"020200": await self.ask("020200", 6)}
        if decode_freeze(got):
            for pid in FROZEN:
                got["02%02X00" % pid] = await self.ask("02%02X00" % pid, 6)
        return decode_freeze(got)

    async def full(self):
        res = dict(codes={}, errors={})
        for name, (cmd, reply) in DTC_MODES.items():
            try:
                res["codes"][name] = parse_dtcs(await self.ask(cmd, 12), reply)
            except ScanError as e:
                res["codes"][name], res["errors"][name] = None, str(e)
        res["monitors"] = decode_monitors(await self.ask("0101", 6))
        if res["codes"]["stored"] is None and res["errors"]["stored"] == SILENT and res["monitors"] and not res["monitors"]["code_count"] and not res["monitors"]["check_engine_light"]:
            res["codes"]["stored"] = []                    # some older cars say nothing instead of "none". The car's own count settles it
            del res["errors"]["stored"]
        if res["codes"]["stored"] is None and res["codes"]["pending"] is None:
            raise ScanError(res["errors"]["stored"])
        res["live"] = await self.live()
        for pid, (key, *_r) in EXTRA.items():
            res[key] = decode_pid(await self.ask("01%02X" % pid, 6), pid)
        res["freeze"] = await self.freeze()
        return res


LIVE_CMDS = ["01%02X" % p for p in PIDS] + [VOLTS]
FULL_CMDS = [c for c, _ in DTC_MODES.values()] + LIVE_CMDS + ["0101"] + ["01%02X" % p for p in EXTRA] + ["020200"] + ["02%02X00" % p for p in FROZEN]
ALLOWED = set(INIT) | {WAKE} | set(FULL_CMDS)                # everything this program ever sends. No 04 (clear codes), nothing that writes


def decode_answers(answers):
    """Raw adapter text collected by the browser -> the same result a scan from this computer gives."""
    if not isinstance(answers, dict):
        raise ScanError("Nothing to read.")

    async def ask(cmd, timeout=0):
        return str(answers.get(cmd, "NO DATA"))
    full = "03" in answers
    if full:
        check_adapter(str(answers.get(WAKE, "")))
    data = asyncio.run(Elm(ask).full() if full else Elm(ask).live())
    live = data["live"] if full else data
    return dict(scan=data if full else None, live=live, verdicts=judge(live), ready=readiness(data["monitors"]) if full else None)


class DemoCar:
    """A pretend car with one fault, P0441. It answers in raw adapter text, so the demo uses the real decoder."""

    def __init__(self, pause=.004):
        self.n, self.pause = 0, pause

    async def ask(self, cmd, timeout=6):
        await asyncio.sleep(self.pause)
        self.n += cmd == "010C"                            # engine speed is asked for once per round
        w = self.n % 8
        rpm, cool, volts = (690 + w * 12) * 4, 40 + min(88, 40 + self.n * 3), 14020 + w * 25
        table = {
            "0100": "41 00 BE 3F E8 13", "03": "43 01 04 41", "07": "47 01 04 41", "0A": "4A 00",
            "010C": "41 0C %02X %02X" % divmod(rpm, 256), "0105": "41 05 %02X" % cool, "0142": "41 42 %02X %02X" % divmod(volts, 256),
            "0106": "41 06 %02X" % (127 + w % 4), "0107": "41 07 84", "0108": "41 08 %02X" % (126 + w % 5), "0109": "41 09 83",
            "010D": "41 0D 00", "012E": "41 2E %02X" % (w * 6), "0101": "41 01 81 07 65 04", "0121": "41 21 00 3A", "0131": "41 31 02 33", "01A6": "41 A6 00 14 3F 3A",
            "0104": "41 04 %02X" % (44 + w), "0110": "41 10 %02X %02X" % divmod(480 + w * 9, 256), "010F": "41 0F 43", "010E": "41 0E %02X" % (150 + w % 4), "0111": "41 11 %02X" % (38 + w % 3),
            "0134": "41 34 %02X %02X 80 00" % divmod(32768 + (w - 4) * 90, 256), "0138": "41 38 %02X %02X 80 00" % divmod(32768 - (w - 4) * 80, 256),
            "0115": "41 15 %02X FF" % (138 + w), "0119": "41 19 %02X FF" % (142 - w), "012F": "41 2F 9E",
            "020200": "42 02 00 04 41", "020C00": "42 0C 00 1C E8", "020D00": "42 0D 00 48", "020500": "42 05 00 80", "020400": "42 04 00 50", "020600": "42 06 00 83", "020700": "42 07 00 85",
            "020800": "42 08 00 7E", "020900": "42 09 00 84", "021000": "42 10 00 05 78", "020F00": "42 0F 00 3C", "020E00": "42 0E 00 B0", "021100": "42 11 00 38", "022E00": "42 2E 00 40", "024200": "42 42 00 37 14"}
        if cmd.startswith("AT"):
            return {"ATZ": "ELM327 v1.4", "ATRV": "14.1V"}.get(cmd, "OK") + "\r\r>"
        d = table.get(cmd)
        return ("7E8 %02X %s \r" % (len(d.split()), d) if d else "NO DATA\r") + "\r>"


class SerialPipe:
    """A USB adapter, or a classic Bluetooth one paired as a serial port. Needs pyserial."""

    def __init__(self, port, baud=38400, factory=None):
        if factory is None:
            try:
                import serial
            except ImportError:
                raise ScanError("Cable scanners need one extra package: pip install pyserial")
            factory = serial.Serial
        try:
            self.port = factory(port, baud, timeout=.2)
        except (OSError, ValueError) as e:
            raise ScanError("Can't open %s: %s" % (port, e))

    async def ask(self, cmd, timeout=6):
        self.port.reset_input_buffer()
        self.port.write((cmd + "\r").encode())
        end, buf = time.monotonic() + timeout, b""
        while time.monotonic() < end:
            buf += self.port.read(64)
            if b">" in buf:
                return buf.decode("ascii", "ignore")
        raise ScanError("The scanner stopped answering. Check the plug and try again.")

    def close(self):
        self.port.close()
