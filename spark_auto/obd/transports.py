"""Ways to reach an ELM327-style adapter. Every transport does one thing: send a command, return the reply.

- MockElm327: a simulated adapter and vehicle. Default, needs no hardware.
- SerialTransport: USB adapters and classic Bluetooth adapters that show up as a serial port (needs pyserial).
- BleTransport: Bluetooth Low Energy adapters (needs bleak).
"""
from __future__ import annotations

import asyncio
import threading
import time
from typing import Protocol

PROMPT = ">"


class Transport(Protocol):
    name: str

    def open(self) -> None: ...
    def close(self) -> None: ...
    def query(self, command: str, timeout: float = 5.0) -> str: ...


def _pairs_from_code(code: str) -> tuple[int, int]:
    """'P0441' -> (0x04, 0x41). The reverse of dtc.decode_pair, used by the simulator."""
    letter = "PCBU".index(code[0].upper())
    high = (letter << 6) | (int(code[1]) << 4) | int(code[2], 16)
    return high, int(code[3:5], 16)


class MockElm327:
    """A pretend adapter plugged into a pretend vehicle.

    It answers the same text commands a real ELM327 does, in the same reply formats
    (including long multi-line CAN replies), so the whole stack above it runs unchanged.
    """

    name = "mock"

    def __init__(self, stored=("P0441", "P0302"), pending=("P0171",), permanent=(), protocol: str = "6",
                 mil: bool | None = None, live: dict | None = None):
        self.stored, self.pending, self.permanent = list(stored), list(pending), list(permanent)
        self.protocol = protocol.upper()
        self.mil = bool(self.stored) if mil is None else mil
        self.live = {"rpm": 742, "coolant_c": 88, "speed_kmh": 0, "load_pct": 21.6, "throttle_pct": 14.9, "module_volts": 13.9}
        if live:
            self.live.update(live)
        self.is_open = False
        self.log: list[str] = []

    @property
    def can(self) -> bool:
        return self.protocol in "6789ABC"

    def open(self) -> None:
        self.is_open = True

    def close(self) -> None:
        self.is_open = False

    def query(self, command: str, timeout: float = 5.0) -> str:
        if not self.is_open:
            raise ConnectionError("mock adapter is not open")
        cmd = command.strip().upper().replace(" ", "")
        self.log.append(cmd)
        return self._answer(cmd) + "\r\r" + PROMPT

    def _answer(self, cmd: str) -> str:
        if cmd == "ATZ":
            return "ELM327 v1.5"
        if cmd == "ATDPN":
            return "A" + self.protocol
        if cmd == "ATRV":
            return f"{self.live['module_volts']:.1f}V"
        if cmd.startswith("AT"):
            return "OK"
        if cmd in ("03", "07", "0A"):
            codes = {"03": self.stored, "07": self.pending, "0A": self.permanent}[cmd]
            return self._dtc_reply(cmd, codes)
        if cmd == "04":
            return "?"  # this template is read-only; the simulator refuses a clear request too
        if cmd.startswith("01") and len(cmd) == 4:
            return self._pid_reply(cmd[2:])
        return "?"

    def _dtc_reply(self, mode: str, codes: list[str]) -> str:
        prefix = f"{int(mode, 16) + 0x40:02X}"
        data = [b for code in codes for b in _pairs_from_code(code)]
        if self.can:
            payload = [int(prefix, 16), len(codes)] + data
            if len(payload) <= 7:
                return " ".join(f"{b:02X}" for b in payload)
            lines = [f"{len(payload):03X}"]
            chunks = [payload[:6]] + [payload[i:i + 7] for i in range(6, len(payload), 7)]
            for n, chunk in enumerate(chunks):
                if n and len(chunk) < 7:
                    chunk = chunk + [0] * (7 - len(chunk))
                lines.append(f"{n % 16:X}: " + " ".join(f"{b:02X}" for b in chunk))
            return "\r".join(lines)
        if not codes:
            return "NO DATA"
        lines = []
        for i in range(0, len(data), 6):
            chunk = data[i:i + 6] + [0] * (6 - len(data[i:i + 6]))
            lines.append(prefix + " " + " ".join(f"{b:02X}" for b in chunk))
        return "\r".join(lines)

    def _pid_reply(self, pid: str) -> str:
        v = self.live
        if pid == "00":
            return "41 00 98 18 80 01"  # supports 01, 04, 05, 0C, 0D, 11, and says the next block exists
        if pid == "01":
            return f"41 01 {(0x80 if self.mil else 0) | (len(self.stored) & 0x7F):02X} 07 E5 00"
        if pid == "04":
            return f"41 04 {round(v['load_pct'] * 255 / 100):02X}"
        if pid == "05":
            return f"41 05 {int(v['coolant_c']) + 40:02X}"
        if pid == "0C":
            raw = int(v["rpm"] * 4)
            return f"41 0C {raw >> 8:02X} {raw & 0xFF:02X}"
        if pid == "0D":
            return f"41 0D {int(v['speed_kmh']):02X}"
        if pid == "11":
            return f"41 11 {round(v['throttle_pct'] * 255 / 100):02X}"
        if pid == "42":
            raw = int(v["module_volts"] * 1000)
            return f"41 42 {raw >> 8:02X} {raw & 0xFF:02X}"
        return "NO DATA"


class SerialTransport:
    """USB adapters and classic Bluetooth adapters paired as a serial port."""

    name = "serial"

    def __init__(self, port: str, baudrate: int = 38400, serial_factory=None):
        self.port, self.baudrate = port, baudrate
        self._factory = serial_factory
        self._ser = None

    def open(self) -> None:
        factory = self._factory
        if factory is None:
            try:
                import serial  # pyserial
            except ImportError as e:
                raise RuntimeError("Serial adapters need pyserial: pip install -r requirements-hardware.txt") from e
            factory = serial.Serial
        self._ser = factory(self.port, self.baudrate, timeout=0.2)

    def close(self) -> None:
        if self._ser is not None:
            self._ser.close()
            self._ser = None

    def query(self, command: str, timeout: float = 5.0) -> str:
        if self._ser is None:
            raise ConnectionError("serial port is not open")
        self._ser.reset_input_buffer()
        self._ser.write((command.strip() + "\r").encode("ascii"))
        deadline, buf = time.monotonic() + timeout, b""
        while time.monotonic() < deadline:
            chunk = self._ser.read(64)
            if chunk:
                buf += chunk
                if PROMPT.encode() in buf:
                    return buf.decode("ascii", errors="replace")
        raise TimeoutError(f"no reply to {command!r} within {timeout} s")


class BleTransport:
    """Bluetooth Low Energy adapters.

    These expose one characteristic to write commands to and one that notifies with the
    reply. The IDs differ between adapters, so all three are settings. The defaults are
    the common FFF0 / FFF1 / FFF2 layout.
    """

    name = "ble"
    DEFAULT_NOTIFY = "0000fff1-0000-1000-8000-00805f9b34fb"
    DEFAULT_WRITE = "0000fff2-0000-1000-8000-00805f9b34fb"

    def __init__(self, address: str, write_uuid: str = "", notify_uuid: str = "", client_factory=None):
        self.address = address
        self.write_uuid = write_uuid or self.DEFAULT_WRITE
        self.notify_uuid = notify_uuid or self.DEFAULT_NOTIFY
        self._factory = client_factory
        self._client = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._buf = bytearray()
        self._got_prompt: asyncio.Event | None = None

    def _run(self, coro, timeout: float):
        return asyncio.run_coroutine_threadsafe(coro, self._loop).result(timeout)

    def _on_notify(self, _sender, data: bytearray) -> None:
        self._buf.extend(data)
        if PROMPT.encode() in data and self._got_prompt is not None:
            self._got_prompt.set()

    def open(self) -> None:
        factory = self._factory
        if factory is None:
            try:
                from bleak import BleakClient
            except ImportError as e:
                raise RuntimeError("Bluetooth LE adapters need bleak: pip install -r requirements-hardware.txt") from e
            factory = BleakClient
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._loop.run_forever, daemon=True, name="spark-auto-ble")
        self._thread.start()

        async def connect():
            self._got_prompt = asyncio.Event()
            self._client = factory(self.address)
            await self._client.connect()
            await self._client.start_notify(self.notify_uuid, self._on_notify)

        self._run(connect(), 30)

    def close(self) -> None:
        if self._loop is None:
            return
        if self._client is not None:
            try:
                self._run(self._client.disconnect(), 10)
            finally:
                self._client = None
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._thread.join(5)
        self._loop.close()
        self._loop = None

    def query(self, command: str, timeout: float = 5.0) -> str:
        if self._client is None:
            raise ConnectionError("Bluetooth adapter is not connected")

        async def ask():
            self._buf.clear()
            self._got_prompt.clear()
            await self._client.write_gatt_char(self.write_uuid, (command.strip() + "\r").encode("ascii"))
            await asyncio.wait_for(self._got_prompt.wait(), timeout)
            return bytes(self._buf).decode("ascii", errors="replace")

        try:
            return self._run(ask(), timeout + 2)
        except (asyncio.TimeoutError, TimeoutError) as e:
            raise TimeoutError(f"no reply to {command!r} within {timeout} s") from e
