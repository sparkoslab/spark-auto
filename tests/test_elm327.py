import asyncio

import pytest

from spark_auto.obd import AdapterError, BleTransport, Elm327, MockElm327, SerialTransport


def test_scan_reads_everything_from_the_simulated_adapter():
    mock = MockElm327(stored=["P0441", "P0302"], pending=["P0171"], permanent=["P0420"])
    result = Elm327(mock).scan()
    assert result.stored == ["P0441", "P0302"] and result.pending == ["P0171"] and result.permanent == ["P0420"]
    assert result.mil_on is True and result.reported_count == 2
    assert result.protocol.startswith("CAN 11-bit") and result.adapter == "mock"
    assert result.live["engine_rpm"] == {"value": 742.0, "unit": "rpm"}
    assert result.live["coolant_temp"] == {"value": 190.4, "unit": "°F"}
    assert result.live["vehicle_speed"]["unit"] == "mph" and result.live["module_voltage"]["value"] == 13.9


def test_setup_commands_come_first_and_nothing_ever_clears_codes():
    mock = MockElm327()
    scanner = Elm327(mock)
    scanner.scan(); scanner.live(); scanner.scan()
    assert mock.log[:6] == ["ATZ", "ATE0", "ATL0", "ATS1", "ATH0", "ATSP0"]
    assert mock.log.count("ATZ") == 1                      # connects once, then reuses the link
    assert "04" not in mock.log                            # mode 04 = clear codes: never sent
    assert all(c.startswith("AT") or c[:2] in ("01", "03", "07", "0A") for c in mock.log)


@pytest.mark.parametrize("count", [0, 1, 2, 3, 4, 7, 12])
@pytest.mark.parametrize("protocol", ["6", "8", "3", "5"])
def test_any_number_of_codes_on_can_and_older_protocols(count, protocol):
    codes = [f"P0{300 + n}" for n in range(count)]
    result = Elm327(MockElm327(stored=codes, pending=[], protocol=protocol)).scan(live=False)
    assert result.stored == codes
    assert result.mil_on is (count > 0)


def test_no_codes_and_light_off():
    result = Elm327(MockElm327(stored=[], pending=[])).scan()
    assert result.stored == [] and result.pending == [] and result.mil_on is False and result.reported_count == 0


def test_vehicle_not_answering_is_reported_plainly():
    class Silent(MockElm327):
        def _answer(self, cmd):
            return "UNABLE TO CONNECT" if cmd == "0100" else super()._answer(cmd)
    with pytest.raises(AdapterError):
        Elm327(Silent()).scan()

    class IgnitionOff(MockElm327):
        def _answer(self, cmd):
            return "NO DATA" if cmd[:2] == "01" else super()._answer(cmd)
    with pytest.raises(AdapterError, match="ignition"):
        Elm327(IgnitionOff()).scan()


class FakeSerialPort:
    """A serial port with a simulated adapter on the other end. Replies arrive in small pieces, as they do on a real port."""

    def __init__(self, port, baudrate, timeout):
        self.port, self.baudrate, self.sim, self.pending, self.closed = port, baudrate, MockElm327(), b"", False
        self.sim.open()

    def reset_input_buffer(self):
        self.pending = b""

    def write(self, data):
        self.pending = self.sim.query(data.decode().strip()).encode()

    def read(self, n):
        piece, self.pending = self.pending[:5], self.pending[5:]
        return piece

    def close(self):
        self.closed = True


def test_serial_transport_end_to_end_with_a_fake_port():
    transport = SerialTransport("/dev/fake", 38400, serial_factory=FakeSerialPort)
    scanner = Elm327(transport)
    result = scanner.scan()
    assert result.stored == ["P0441", "P0302"] and result.adapter == "serial"
    port = transport._ser
    scanner.close()
    assert port.closed and transport._ser is None


def test_serial_transport_times_out_when_nothing_answers():
    class Dead(FakeSerialPort):
        def write(self, data):
            self.pending = b""
    transport = SerialTransport("/dev/fake", serial_factory=Dead)
    transport.open()
    with pytest.raises(TimeoutError):
        transport.query("ATZ", timeout=0.3)


class FakeBleClient:
    """A Bluetooth LE adapter: commands are written to one characteristic, replies come back as notifications in 20-byte pieces."""

    def __init__(self, address):
        self.address, self.sim, self.callback, self.connected, self.written_to = address, MockElm327(), None, False, set()

    async def connect(self):
        self.sim.open(); self.connected = True

    async def disconnect(self):
        self.connected = False

    async def start_notify(self, uuid, callback):
        self.notify_uuid, self.callback = uuid, callback

    async def write_gatt_char(self, uuid, data):
        self.written_to.add(uuid)
        reply = self.sim.query(data.decode().strip()).encode()

        async def send():
            for i in range(0, len(reply), 20):
                await asyncio.sleep(0)
                self.callback(None, bytearray(reply[i:i + 20]))
        asyncio.ensure_future(send())


def test_ble_transport_end_to_end_with_a_fake_adapter():
    made = []
    def factory(address):
        made.append(FakeBleClient(address)); return made[-1]
    transport = BleTransport("AA:BB:CC:DD:EE:FF", client_factory=factory)
    scanner = Elm327(transport)
    result = scanner.scan()
    assert result.stored == ["P0441", "P0302"] and result.pending == ["P0171"] and result.adapter == "ble"
    assert made[0].notify_uuid == BleTransport.DEFAULT_NOTIFY and made[0].written_to == {BleTransport.DEFAULT_WRITE}
    scanner.close()
    assert made[0].connected is False


def test_ble_transport_uses_your_own_ids_when_given():
    made = []
    def factory(address):
        made.append(FakeBleClient(address)); return made[-1]
    transport = BleTransport("X", write_uuid="write-id", notify_uuid="notify-id", client_factory=factory)
    transport.open()
    assert "ELM327" in transport.query("ATZ")
    assert made[0].notify_uuid == "notify-id" and made[0].written_to == {"write-id"}
    transport.close()


def test_hardware_libraries_are_optional_and_say_what_to_install(monkeypatch):
    import builtins
    real = builtins.__import__
    def no_hardware(name, *a, **k):
        if name in ("serial", "bleak"):
            raise ImportError(name)
        return real(name, *a, **k)
    monkeypatch.setattr(builtins, "__import__", no_hardware)
    with pytest.raises(RuntimeError, match="requirements-hardware.txt"):
        SerialTransport("/dev/none").open()
    with pytest.raises(RuntimeError, match="requirements-hardware.txt"):
        BleTransport("none").open()
