"""The scanner: sets the adapter up, then reads trouble codes and a few live values.

Read-only on purpose. It never sends mode 04 (clear codes) or anything else that
changes the vehicle.
"""
from __future__ import annotations

import threading
from dataclasses import asdict, dataclass, field

from .dtc import AdapterError, NoData, decode_dtc_reply, reply_bytes
from .transports import Transport

SETUP = ("ATE0", "ATL0", "ATS1", "ATH0", "ATSP0")
CAN_PROTOCOLS = set("6789ABC")
PROTOCOL_NAMES = {
    "1": "SAE J1850 PWM", "2": "SAE J1850 VPW", "3": "ISO 9141-2", "4": "ISO 14230-4 KWP (slow start)",
    "5": "ISO 14230-4 KWP (fast start)", "6": "CAN 11-bit, 500 kbit/s", "7": "CAN 29-bit, 500 kbit/s",
    "8": "CAN 11-bit, 250 kbit/s", "9": "CAN 29-bit, 250 kbit/s", "A": "SAE J1939 CAN",
}
# pid -> (key, unit, bytes needed, formula). US units, since the viewer works in inches.
LIVE_PIDS = {
    "0C": ("engine_rpm", "rpm", 2, lambda d: (d[0] * 256 + d[1]) / 4),
    "05": ("coolant_temp", "°F", 1, lambda d: round((d[0] - 40) * 9 / 5 + 32, 1)),
    "0D": ("vehicle_speed", "mph", 1, lambda d: round(d[0] * 0.621371, 1)),
    "04": ("engine_load", "%", 1, lambda d: round(d[0] * 100 / 255, 1)),
    "11": ("throttle_position", "%", 1, lambda d: round(d[0] * 100 / 255, 1)),
    "42": ("module_voltage", "V", 2, lambda d: round((d[0] * 256 + d[1]) / 1000, 2)),
}


@dataclass
class ScanResult:
    adapter: str
    protocol: str
    mil_on: bool | None
    reported_count: int | None
    stored: list[str] = field(default_factory=list)
    pending: list[str] = field(default_factory=list)
    permanent: list[str] = field(default_factory=list)
    live: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


class Elm327:
    def __init__(self, transport: Transport):
        self.transport = transport
        self.protocol_code = ""
        self._ready = False
        self._lock = threading.Lock()  # one conversation with the adapter at a time

    @property
    def can(self) -> bool:
        return self.protocol_code in CAN_PROTOCOLS

    def connect(self) -> None:
        self.transport.open()
        self.transport.query("ATZ", timeout=8)
        for command in SETUP:
            self.transport.query(command)
        try:  # the first real request makes the adapter find the vehicle's protocol
            reply_bytes(self.transport.query("0100", timeout=12))
        except NoData as e:
            self.transport.close()
            raise AdapterError("The vehicle did not answer. Is the ignition on?") from e
        except AdapterError:
            self.transport.close()
            raise
        reply = self.transport.query("ATDPN").replace(">", "").strip().upper()
        self.protocol_code = reply[-1:] if reply else ""
        self._ready = True

    def close(self) -> None:
        self._ready = False
        self.transport.close()

    def _pid(self, pid: str) -> list[int] | None:
        """Data bytes of a mode 01 reply, or None when the vehicle does not support the PID."""
        try:
            for data in reply_bytes(self.transport.query("01" + pid)):
                if data[:2] == [0x41, int(pid, 16)]:
                    return data[2:]
        except NoData:
            return None
        return None

    def read_codes(self, mode: str) -> list[str]:
        return decode_dtc_reply(self.transport.query(mode, timeout=10), mode, self.can)

    def read_live(self) -> dict:
        out = {}
        for pid, (key, unit, need, formula) in LIVE_PIDS.items():
            data = self._pid(pid)
            if data is not None and len(data) >= need:
                out[key] = {"value": formula(data), "unit": unit}
        return out

    def scan(self, live: bool = True) -> ScanResult:
        with self._lock:
            if not self._ready:
                self.connect()
            status = self._pid("01")
            result = ScanResult(
                adapter=self.transport.name,
                protocol=PROTOCOL_NAMES.get(self.protocol_code, "unknown"),
                mil_on=bool(status[0] & 0x80) if status else None,
                reported_count=status[0] & 0x7F if status else None,
                stored=self.read_codes("03"),
                pending=self.read_codes("07"),
            )
            try:
                result.permanent = self.read_codes("0A")
            except AdapterError:
                result.permanent = []  # older vehicles and adapters do not know mode 0A
            if live:
                result.live = self.read_live()
            return result

    def live(self) -> dict:
        with self._lock:
            if not self._ready:
                self.connect()
            return self.read_live()
