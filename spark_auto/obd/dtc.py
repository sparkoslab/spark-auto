"""Decode OBD-II trouble codes from raw ELM327 replies and describe them in plain English."""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

_LETTERS = "PCBU"
_SYSTEMS = {"P": "Powertrain", "C": "Chassis", "B": "Body", "U": "Network"}
_HEX_PAIR = re.compile(r"^[0-9A-F]{2}$")
_NOISE = ("SEARCHING", "BUS INIT", "STOPPED", "ELM327", "OK")
# Every reply to a trouble-code request starts with the request mode plus 0x40.
REPLY_PREFIX = {"03": "43", "07": "47", "0A": "4A"}


class NoData(Exception):
    """The vehicle answered that it has nothing to report for this request."""


class AdapterError(Exception):
    """The adapter could not talk to the vehicle."""


def decode_pair(high: int, low: int) -> str:
    """Two bytes -> one code. The top two bits pick the letter, the next two the first digit."""
    return f"{_LETTERS[high >> 6]}{(high >> 4) & 0x3}{high & 0xF:X}{low:02X}"


def _clean_lines(raw: str) -> list[str]:
    lines = []
    for line in raw.replace(">", "").replace("\r", "\n").split("\n"):
        line = line.strip().upper()
        if line and not any(line.startswith(n) for n in _NOISE):
            lines.append(line)
    return lines


def reply_bytes(raw: str) -> list[list[int]]:
    """Split a raw adapter reply into one list of bytes per message.

    Handles plain single-line replies, several control units answering on separate
    lines, and long CAN replies that arrive as a length line followed by numbered
    lines ("0: ...", "1: ...").
    """
    lines = _clean_lines(raw)
    if not lines:
        raise NoData("empty reply")
    joined = " ".join(lines)
    if "NO DATA" in joined:
        raise NoData("NO DATA")
    for problem in ("UNABLE TO CONNECT", "CAN ERROR", "BUS ERROR", "BUFFER FULL", "FB ERROR", "DATA ERROR"):
        if problem in joined:
            raise AdapterError(problem)
    if "?" in lines:
        raise AdapterError("the adapter did not understand the command")

    messages: list[list[int]] = []
    current: list[int] | None = None
    expected = 0
    for line in lines:
        tokens = line.split()
        numbered = re.match(r"^([0-9A-F]):$", tokens[0]) if tokens else None
        if len(tokens) == 1 and re.fullmatch(r"[0-9A-F]{3}", tokens[0]):
            if current:
                messages.append(current[:expected] if expected else current)
            current, expected = [], int(tokens[0], 16)
            continue
        if numbered and current is not None:
            current.extend(int(t, 16) for t in tokens[1:] if _HEX_PAIR.match(t))
            continue
        if current is not None:
            messages.append(current[:expected] if expected else current)
            current, expected = None, 0
        if len(tokens) == 1 and len(line) % 2 == 0 and re.fullmatch(r"[0-9A-F]+", line):
            tokens = [line[i:i + 2] for i in range(0, len(line), 2)]  # spaces switched off
        data = [int(t, 16) for t in tokens if _HEX_PAIR.match(t)]
        if data:
            messages.append(data)
    if current:
        messages.append(current[:expected] if expected else current)
    return messages


def decode_dtc_reply(raw: str, mode: str, can: bool) -> list[str]:
    """Raw reply to mode 03 / 07 / 0A -> list of codes, in order, without repeats.

    On CAN the byte after the reply prefix is the number of codes. Older protocols
    have no count byte and pad each line to three codes with zeros.
    """
    prefix = int(REPLY_PREFIX[mode], 16)
    try:
        messages = reply_bytes(raw)
    except NoData:
        return []
    codes: list[str] = []
    for data in messages:
        if not data or data[0] != prefix:
            continue
        body = data[1:]
        if can:
            if not body:
                continue
            count, body = body[0], body[1:]
            body = body[:count * 2]
        for i in range(0, len(body) - 1, 2):
            high, low = body[i], body[i + 1]
            if high == 0 and low == 0:
                continue
            code = decode_pair(high, low)
            if code not in codes:
                codes.append(code)
    return codes


@lru_cache(maxsize=4)
def load_descriptions(path: str) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))["codes"]


def describe(code: str, descriptions: dict) -> dict:
    """Plain-English entry for one code. Unknown codes still get their system and type."""
    code = code.upper()
    entry = descriptions.get(code, {})
    maker_specific = len(code) == 5 and code[1] in "13"
    return {
        "code": code,
        "system": _SYSTEMS.get(code[:1], "Unknown"),
        "title": entry.get("title") or ("Maker-specific code" if maker_specific else "Code not in the built-in list"),
        "meaning": entry.get("meaning") or (
            "This code is defined by the vehicle maker, not by the shared standard. Look it up in your vehicle's service documents."
            if maker_specific else "Add it to data/dtc_generic.json or look it up in your vehicle's service documents."),
        "severity": entry.get("severity", "unknown"),
        "check_first": entry.get("check_first", []),
        "known": bool(entry),
    }
