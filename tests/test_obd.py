import asyncio
from concurrent.futures import ThreadPoolExecutor

import pytest
from spark_auto import obd


def test_demo_car_goes_through_the_real_decoder():
    r = asyncio.run(obd.Elm(obd.DemoCar(0).ask).full())
    assert r["codes"] == dict(stored=["P0441"], pending=["P0441"], permanent=[])
    assert r["freeze"]["code"] == "P0441" and {"name": "Speed", "key": "speed_mph", "value": 45, "unit": "mph"} in r["freeze"]["values"]
    assert 13 < r["live"]["battery_v"] < 15 and r["monitors"]["check_engine_light"]


@pytest.mark.parametrize("raw,want", [
    ("7E8 04 43 01 04 41 \r\r>", ["P0441"]), ("7E8 02 43 00 \r\r>", []), ("7E8 04 43 01 01 71 \r7E9 04 43 01 07 00 \r\r>", ["P0171", "P0700"]),
    ("18 DA F1 10 04 43 01 04 41 \r\r>", ["P0441"]), ("7E8 10 08 43 03 01 71 01 74 \r7E8 21 04 20 00 00 00 00 00 \r\r>", ["P0171", "P0174", "P0420"]),
    ("48 6B 10 43 04 41 00 00 00 00 4B \r\r>", ["P0441"]), ("SEARCHING...\r7E8 04 43 01 C1 00 \r\r>", ["U0100"])])
def test_codes(raw, want):
    assert obd.parse_dtcs(raw) == want


@pytest.mark.parametrize("raw", ["UNABLE TO CONNECT\r\r>", "CAN ERROR\r\r>", "NO DATA\r\r>", "?\r\r>", "7E8 10 08 43 03 01 71 01 74 \r\r>"])
def test_bad_answers_are_never_read_as_no_codes(raw):
    with pytest.raises(obd.ScanError):
        obd.parse_dtcs(raw)


def test_numbers():
    assert obd.decode_pid("7E8 04 41 0C 1A F8 \r>", 0x0C) == 1726 and obd.decode_pid("7E8 03 41 05 7B \r>", 0x05) == 181 and obd.decode_pid("NO DATA\r>", 0x05) is None
    assert obd.decode_volts("12.4V\r>") == 12.4


def test_nothing_that_writes_or_clears_is_ever_sent():
    assert not [c for c in obd.ALLOWED if not c.startswith("AT") and c[:2] not in ("01", "02", "03", "07", "0A")]
    sent = []

    class Spy(obd.DemoCar):
        async def ask(self, cmd, timeout=6):
            sent.append(cmd)
            return await super().ask(cmd, timeout)

    async def go():
        e = obd.Elm(Spy(0).ask)
        await e.setup()
        await e.full()
        await e.live()
    asyncio.run(go())
    assert sent and set(sent) <= obd.ALLOWED


def test_browser_answers_decode_the_same():
    async def collect():
        car = obd.DemoCar(0)
        return {c: await car.ask(c) for c in [*obd.INIT, obd.WAKE, *obd.FULL_CMDS]}
    r = obd.decode_answers(asyncio.run(collect()))
    assert r["scan"]["codes"]["stored"] == ["P0441"] and r["scan"]["freeze"]["code"] == "P0441" and r["ready"]["level"] == "bad"
    with pytest.raises(obd.ScanError):
        obd.decode_answers({"0100": "SEARCHING...\rUNABLE TO CONNECT\r\r>", "03": "NO DATA"})


def test_cable_scanner():
    class Port:
        """A pretend serial port with the demo car on the other end."""
        def __init__(self, *a, **k):
            self.car, self.buf = obd.DemoCar(0), b""

        def reset_input_buffer(self):
            self.buf = b""

        def write(self, b):
            with ThreadPoolExecutor(1) as t:                # its own thread, because the scan is already running an event loop
                self.buf = t.submit(asyncio.run, self.car.ask(b.decode().strip())).result().encode()

        def read(self, n):
            out, self.buf = self.buf[:n], self.buf[n:]
            return out
    r = asyncio.run(obd.Elm(obd.SerialPipe("x", factory=Port).ask).full())
    assert r["codes"]["stored"] == ["P0441"]
