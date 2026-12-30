import pytest

from spark_auto.obd.dtc import AdapterError, NoData, decode_dtc_reply, decode_pair, describe, load_descriptions, reply_bytes
from spark_auto.obd.transports import _pairs_from_code


@pytest.mark.parametrize("high,low,code", [(0x04, 0x41, "P0441"), (0x01, 0x71, "P0171"), (0x03, 0x02, "P0302"),
                                           (0x21, 0x35, "P2135"), (0x40, 0x35, "C0035"), (0x91, 0x23, "B1123"), (0xC1, 0x00, "U0100")])
def test_decode_pair(high, low, code):
    assert decode_pair(high, low) == code
    assert _pairs_from_code(code) == (high, low)


def test_can_single_line():
    assert decode_dtc_reply("43 02 04 41 03 02 \r\r>", "03", can=True) == ["P0441", "P0302"]


def test_can_no_codes():
    assert decode_dtc_reply("43 00 \r\r>", "03", can=True) == []


def test_can_long_reply_on_numbered_lines():
    raw = "00A \r0: 43 04 04 41 03 02 \r1: 01 71 04 20 00 00 00 \r\r>"
    assert decode_dtc_reply(raw, "03", can=True) == ["P0441", "P0302", "P0171", "P0420"]


def test_can_two_control_units_answer():
    assert decode_dtc_reply("43 01 04 41\r43 01 07 00\r\r>", "03", can=True) == ["P0441", "P0700"]


def test_older_protocol_pads_with_zeros_and_has_no_count():
    raw = "43 04 41 03 02 01 71 \r43 04 20 00 00 00 00 \r\r>"
    assert decode_dtc_reply(raw, "03", can=False) == ["P0441", "P0302", "P0171", "P0420"]


def test_spaces_switched_off():
    assert decode_dtc_reply("4302044103020000\r>", "03", can=True) == ["P0441", "P0302"]


def test_pending_and_permanent_prefixes():
    assert decode_dtc_reply("47 01 01 71 \r>", "07", can=True) == ["P0171"]
    assert decode_dtc_reply("4A 01 04 20 \r>", "0A", can=True) == ["P0420"]
    assert decode_dtc_reply("47 01 01 71 \r>", "03", can=True) == []      # a reply to a different request is ignored


def test_searching_line_is_ignored():
    assert decode_dtc_reply("SEARCHING...\r43 01 04 41 \r\r>", "03", can=True) == ["P0441"]


def test_no_data_means_no_codes():
    assert decode_dtc_reply("NO DATA\r\r>", "03", can=False) == []
    with pytest.raises(NoData):
        reply_bytes("NO DATA\r>")


@pytest.mark.parametrize("raw", ["UNABLE TO CONNECT\r>", "CAN ERROR\r>", "?\r>", "BUS ERROR\r>"])
def test_adapter_trouble_is_an_error_not_an_empty_list(raw):
    with pytest.raises(AdapterError):
        decode_dtc_reply(raw, "03", can=True)


def test_describe_known_unknown_and_maker_specific(settings):
    table = load_descriptions(str(settings.dtc_file))
    known = describe("p0441", table)
    assert known["known"] and known["system"] == "Powertrain" and "purge" in known["title"].lower() and known["check_first"]
    assert describe("P0999", table)["known"] is False
    assert describe("P1234", table)["title"] == "Maker-specific code"
    assert describe("U0100", table)["system"] == "Network"


def test_description_file_is_well_formed(settings):
    import re
    table = load_descriptions(str(settings.dtc_file))
    assert len(table) >= 90
    for code, entry in table.items():
        assert re.fullmatch(r"[PCBU][02][0-9A-F]{3}", code), f"{code} is not a standard code"
        assert entry["title"] and entry["meaning"] and entry["severity"] in ("low", "medium", "high")
        assert isinstance(entry["check_first"], list) and entry["check_first"]
