"""Live Camera Mechanic Co-Pilot: Nut/Bolt Direction Checker + Multimeter Reader & Probe Coach.

Pure Python standard library only. Local-first deterministic guidance with optional local VLM frame hook.
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from typing import Any, Dict, List

LOCAL_NOTE = "100% local guidance. Camera frames stay on your device unless you point SPARK_AUTO_VLM_URL at a local vision model."

WRENCH_ORIENTATIONS: Dict[str, Dict[str, Any]] = {
    "facing": {
        "id": "facing",
        "label": "Facing you (Standard)",
        "desc": "You are looking straight at the bolt head or nut.",
        "mirror": False,
        "upside_down": False,
    },
    "upside_down": {
        "id": "upside_down",
        "label": "Upside-Down (Under car / overhead)",
        "desc": "Bolt points DOWN toward your face while you lie underneath, or you reach up over a bracket.",
        "mirror": False,
        "upside_down": True,
    },
    "rear_facing": {
        "id": "rear_facing",
        "label": "Rear-Facing (Behind bracket / mirror)",
        "desc": "Bolt head faces AWAY from you (e.g., rear of alternator, caliper bracket bolts from outside).",
        "mirror": True,
        "upside_down": False,
    },
    "under_rear": {
        "id": "under_rear",
        "label": "Under-Car + Rear-Facing",
        "desc": "Reaching behind a suspension arm or crossmember from underneath with the bolt pointing away.",
        "mirror": True,
        "upside_down": True,
    },
}

MULTIMETER_MODES: Dict[str, Dict[str, Any]] = {
    "dc_v": {
        "id": "dc_v",
        "label": "DC Volts (DC V)",
        "dial": "DC V (20V or Auto)",
        "red_jack": "V/Ω/mA",
        "black_jack": "COM",
        "power_state": "Circuit ON (Key ON or Engine Running as required)",
        "connection": "PARALLEL — touch probes across battery posts or signal wire to battery negative/chassis ground.",
        "test_points": {
            "red": "Positive (+) terminal, fuse test tab, or sensor signal/power wire",
            "black": "Battery negative (-) post or clean bare metal chassis ground",
        },
        "pre_touch_checks": [
            "Black probe plugged firmly into COM jack.",
            "Red probe plugged into V/Ω/mA jack (NOT the 10A jack!).",
            "Dial set to DC Volts (DC V), 20V range if manual.",
            "Keep fingers behind the plastic probe guards.",
        ],
        "presets": [
            {"label": "12.64 V — Healthy Battery (Off)", "value": "12.64 V", "target": "battery"},
            {"label": "14.25 V — Alternator Charging OK", "value": "14.25 V", "target": "alternator"},
            {"label": "11.72 V — Weak / Discharged Battery", "value": "11.72 V", "target": "battery"},
            {"label": "15.40 V — Overcharging Regulator Fault", "value": "15.40 V", "target": "alternator"},
            {"label": "5.01 V — 5V Sensor Reference OK", "value": "5.01 V", "target": "sensor_5v"},
        ],
    },
    "ohms": {
        "id": "ohms",
        "label": "Resistance (Ω)",
        "dial": "Ω (Ohms — 200Ω or Auto Ω)",
        "red_jack": "V/Ω/mA",
        "black_jack": "COM",
        "power_state": "POWER OFF — Key OFF and unplug the part before touching probes!",
        "connection": "Across the unplugged component pins (e.g. EVAP purge solenoid, coil primary, sensor).",
        "test_points": {
            "red": "Component terminal 1 (unplugged, zero power)",
            "black": "Component terminal 2 (unplugged, zero power)",
        },
        "pre_touch_checks": [
            "Turn ignition OFF and unplug the component or disconnect battery negative.",
            "Black probe in COM, Red probe in V/Ω/mA.",
            "Touch red & black tips together first — should read ~0.1–0.3 Ω (lead resistance).",
            "NEVER measure Ohms on a live powered circuit (can blow meter protection).",
        ],
        "presets": [
            {"label": "28.4 Ω — EVAP Purge Valve OK (20–40 Ω)", "value": "28.4 Ω", "target": "solenoid"},
            {"label": "0.8 Ω — Ignition Coil Primary OK", "value": "0.8 Ω", "target": "coil"},
            {"label": "OL — Open Winding / Broken Wire", "value": "OL", "target": "solenoid"},
            {"label": "0.0 Ω — Dead Short", "value": "0.0 Ω", "target": "solenoid"},
        ],
    },
    "continuity": {
        "id": "continuity",
        "label": "Continuity (Beep)",
        "dial": "Continuity (beep / diode icon)",
        "red_jack": "V/Ω/mA",
        "black_jack": "COM",
        "power_state": "POWER OFF — Circuit MUST be unpowered before testing!",
        "connection": "One probe on each end of the fuse, switch, or wire you are checking.",
        "test_points": {
            "red": "One blade of fuse or wire end A (circuit unpowered)",
            "black": "Other blade of fuse or wire end B (circuit unpowered)",
        },
        "pre_touch_checks": [
            "Power OFF / pull the fuse out of the fuse box before testing.",
            "Black probe in COM, Red probe in V/Ω/mA.",
            "Touch probe tips together to verify the meter beeps.",
            "Beep + <1 Ω = good path. Silence / OL = blown fuse or broken wire.",
        ],
        "presets": [
            {"label": "0.2 Ω (Beep) — Good Fuse / Intact Wire", "value": "0.2 Ω", "target": "fuse"},
            {"label": "OL (No Beep) — Blown Fuse / Open Wire", "value": "OL", "target": "fuse"},
            {"label": "14.5 Ω — High-Resistance Corroded Ground", "value": "14.5 Ω", "target": "ground"},
        ],
    },
    "amps": {
        "id": "amps",
        "label": "DC Amps (10A Parasitic Draw)",
        "dial": "10A DC (DC A)",
        "red_jack": "10A",
        "black_jack": "COM",
        "power_state": "Key OFF, doors latched, modules asleep (wait 15–30 min). DO NOT CRANK!",
        "connection": "IN SERIES ONLY — unbolt battery negative cable; Black to negative post, Red to negative cable clamp.",
        "test_points": {
            "red": "Disconnected battery negative cable clamp (in series!)",
            "black": "Bare battery negative (-) post (in series!)",
        },
        "pre_touch_checks": [
            "MOVE RED PROBE TO THE 10A FUSED JACK! Black stays in COM.",
            "Connect IN SERIES between the unbolted negative cable and negative post.",
            "NEVER touch probes across Battery (+) and (-) in Amps mode — instant short & blown meter fuse!",
            "Never start the engine or turn headlights on while the meter is in series (exceeds 10A).",
        ],
        "presets": [
            {"label": "0.025 A (25 mA) — Normal Sleep Draw", "value": "0.025 A", "target": "parasitic"},
            {"label": "0.18 A (180 mA) — Parasitic Drain Present!", "value": "0.18 A", "target": "parasitic"},
            {"label": "1.45 A — Module Awake / Trunk Light Stuck On", "value": "1.45 A", "target": "parasitic"},
        ],
    },
}


def wrench_direction(
    orientation: str = "facing",
    left_hand: bool = False,
    goal: str = "loosen",
    handle_clock: int = 12,
    frame_b64: str = "",
) -> Dict[str, Any]:
    """Compute exact wrench rotation & pull direction from the user's eye perspective."""
    ori = WRENCH_ORIENTATIONS.get(orientation)
    if not ori:
        raise ValueError("Unknown orientation. Choose: %s" % ", ".join(WRENCH_ORIENTATIONS))
    goal = "tighten" if str(goal).lower() == "tighten" else "loosen"
    flip = bool(ori["mirror"]) ^ bool(left_hand)
    loosen_dir = "CW" if flip else "CCW"
    tighten_dir = "CCW" if flip else "CW"
    active_dir = loosen_dir if goal == "loosen" else tighten_dir

    clk = 6 if int(handle_clock or 12) == 6 else 12
    pull_12 = "RIGHT" if active_dir == "CW" else "LEFT"
    pull_6 = "LEFT" if active_dir == "CW" else "RIGHT"
    pull_now = pull_12 if clk == 12 else pull_6

    warnings: List[str] = []
    if left_hand:
        warnings.append("LEFT-HAND (REVERSE) THREAD ACTIVE: direction is opposite of normal bolts!")
    if ori["mirror"]:
        warnings.append("REAR-FACING BOLT: Because the bolt faces AWAY from you, your view is mirrored — follow the arrow below, not instinct!")
    if ori["upside_down"]:
        warnings.append("UPSIDE-DOWN CHECK: Confirm you are looking at the bolt head itself; picture a clock face glued onto the bolt head.")

    vlm_check = _optional_local_vlm(
        frame_b64,
        "You are a mechanic co-pilot. Describe the bolt head orientation (facing camera, rear-facing, upside-down) and confirm if a wrench is visible. Reply in 2 short sentences.",
    )

    return {
        "orientation": ori["id"],
        "orientation_label": ori["label"],
        "orientation_desc": ori["desc"],
        "left_hand": bool(left_hand),
        "goal": goal,
        "handle_clock": clk,
        "loosen_dir": loosen_dir,
        "tighten_dir": tighten_dir,
        "active_dir": active_dir,
        "active_arrow": "↻" if active_dir == "CW" else "↺",
        "pull_12_oclock": pull_12,
        "pull_6_oclock": pull_6,
        "pull_cue": f"Handle at {clk} o'clock → pull {pull_now} ({'Clockwise ↻' if active_dir == 'CW' else 'Counter-Clockwise ↺'}) to {goal.upper()}",
        "warnings": warnings,
        "vlm": vlm_check,
        "local_note": LOCAL_NOTE,
    }


def _parse_reading(text: str) -> Dict[str, Any]:
    raw = str(text or "").strip()
    up = raw.upper()
    if not raw:
        return {"raw": "", "ol": False, "value": None, "unit": ""}
    if up in ("OL", "O.L", "0L", "OPEN", "INF", "∞") or re.search(r"\bO\.?L\b", up):
        return {"raw": raw, "ol": True, "value": None, "unit": "OL"}
    m = re.search(r"([+-]?\d+(?:\.\d+)?)\s*(MV|V|KΩ|KOHM|MΩ|MOHM|Ω|OHM|MA|A)?", up)
    if not m:
        return {"raw": raw, "ol": False, "value": None, "unit": ""}
    val = float(m.group(1))
    unit = (m.group(2) or "").strip()
    if unit == "MV":
        val /= 1000.0
        unit = "V"
    elif unit == "MA":
        val /= 1000.0
        unit = "A"
    elif unit in ("KΩ", "KOHM"):
        val *= 1000.0
        unit = "Ω"
    elif unit in ("MΩ", "MOHM"):
        val *= 1_000_000.0
        unit = "Ω"
    elif unit == "OHM":
        unit = "Ω"
    return {"raw": raw, "ol": False, "value": val, "unit": unit}


def multimeter_coach(
    mode: str = "dc_v",
    reading: str = "",
    target: str = "battery",
    red_jack_actual: str = "",
    black_jack_actual: str = "COM",
    frame_b64: str = "",
) -> Dict[str, Any]:
    """Verify probe jack placement and interpret multimeter readings (with optional local VLM/OCR hook)."""
    m = MULTIMETER_MODES.get(mode)
    if not m:
        raise ValueError("Unknown multimeter mode. Choose: %s" % ", ".join(MULTIMETER_MODES))

    expected_red = m["red_jack"]
    expected_black = m["black_jack"]
    actual_red = red_jack_actual or expected_red
    actual_black = black_jack_actual or expected_black

    jack_warnings: List[str] = []
    probes_ok = True
    if actual_black != expected_black:
        probes_ok = False
        jack_warnings.append(f"Move BLACK probe to {expected_black} (currently in {actual_black}).")
    if actual_red != expected_red:
        probes_ok = False
        if actual_red == "10A" and mode in ("dc_v", "ohms", "continuity"):
            jack_warnings.append("STOP! RED probe is in the 10A jack — touching voltage now creates a DEAD SHORT and blows the meter fuse! Move RED to V/Ω/mA.")
        else:
            jack_warnings.append(f"Move RED probe from {actual_red} to {expected_red} before measuring {m['label']}.")

    vlm_check = _optional_local_vlm(
        frame_b64,
        f"Read the multimeter LCD number and unit (mode: {m['label']}), and check if the red lead is in {expected_red} and black lead is in COM. Reply concisely.",
    )
    reading_str = str(reading or "").strip()
    if not reading_str and vlm_check.get("extracted_reading"):
        reading_str = vlm_check["extracted_reading"]

    parsed = _parse_reading(reading_str)
    verdict = "info"
    headline = "Enter a meter reading or tap a preset below"
    meaning = f"Verify black probe in {expected_black} and red probe in {expected_red}, then read the LCD."
    expected_range = ""

    if not probes_ok:
        verdict = "stop"
        headline = "Fix probe jack placement BEFORE touching leads"
        meaning = " ".join(jack_warnings)
    elif parsed["ol"]:
        if mode in ("ohms", "continuity"):
            verdict = "stop"
            headline = "OL — Open Circuit / Broken Path"
            meaning = "No electrical path between probes. On a fuse, the fuse is blown; on a solenoid or wire, there is an internal break."
            expected_range = "< 1 Ω (fuse/wire) or 10–100 Ω (typical solenoid)"
        else:
            verdict = "soon"
            headline = "OL — Over Range"
            meaning = "The voltage or current exceeds the selected manual range. Turn dial to the next higher range."
    elif parsed["value"] is not None:
        v = parsed["value"]
        if mode == "dc_v":
            if target == "sensor_5v":
                expected_range = "4.85 – 5.15 V"
                if 4.85 <= v <= 5.15:
                    verdict, headline, meaning = "safe", f"{v:.2f} V — 5V Reference Good", "Clean 5V ECU sensor reference voltage."
                elif v < 0.5:
                    verdict, headline, meaning = "stop", f"{v:.2f} V — Missing 5V Reference", "Short to ground, blown ECU fuse, or open 5V reference wire."
                else:
                    verdict, headline, meaning = "soon", f"{v:.2f} V — Out of 5V Spec", "Expected 4.85–5.15 V. Check for a shorted sensor pulling the 5V bus down."
            elif target == "alternator" or v >= 13.3:
                expected_range = "13.7 – 14.7 V (engine running)"
                if 13.7 <= v <= 14.8:
                    verdict, headline, meaning = "safe", f"{v:.2f} V — Charging System Healthy", "Alternator is charging the battery within normal range."
                elif v > 14.8:
                    verdict, headline, meaning = "stop", f"{v:.2f} V — Overcharging!", "Voltage regulator is failing (>14.8 V). Can boil the battery and damage modules."
                else:
                    verdict, headline, meaning = "soon", f"{v:.2f} V — Weak Charging", "Below normal charging voltage. Check belt tension, alternator output, and grounds."
            else:
                expected_range = "12.4 – 12.7 V (key off)"
                if v >= 12.4:
                    verdict, headline, meaning = "safe", f"{v:.2f} V — Battery Fully Charged", "Healthy resting 12V battery voltage."
                elif v >= 12.0:
                    verdict, headline, meaning = "soon", f"{v:.2f} V — Battery Low (~40–70%)", "Charge the battery and load-test it; check for parasitic draw if it drops overnight."
                else:
                    verdict, headline, meaning = "stop", f"{v:.2f} V — Discharged / Dead Battery", "Below 12.0 V. Battery needs charging or replacement (likely dead cell if it won't hold charge)."
        elif mode == "ohms":
            expected_range = "0.5–2 Ω (coil primary) · 20–40 Ω (solenoid)"
            if v < 0.05:
                verdict, headline, meaning = "stop", f"{v:.2f} Ω — Possible Short Circuit", "Zero resistance across a solenoid/sensor usually indicates an internal short."
            elif target == "coil":
                if 0.3 <= v <= 3.0:
                    verdict, headline, meaning = "safe", f"{v:.2f} Ω — Coil Primary In Range", "Typical ignition coil primary winding resistance (confirm in your manual)."
                else:
                    verdict, headline, meaning = "soon", f"{v:.2f} Ω — Outside Typical Coil Spec", "Compare with your vehicle's factory manual specification."
            else:
                if 10.0 <= v <= 80.0:
                    verdict, headline, meaning = "safe", f"{v:.1f} Ω — Solenoid Winding Healthy", "Typical automotive solenoid resistance (e.g. EVAP purge valve 20–40 Ω)."
                else:
                    verdict, headline, meaning = "soon", f"{v:.1f} Ω — Check Manual Spec", "Verify this resistance against your repair manual for the specific component."
        elif mode == "continuity":
            expected_range = "< 1.0 Ω with beep"
            if v <= 1.0:
                verdict, headline, meaning = "safe", f"{v:.2f} Ω — Good Continuity", "Solid electrical path through the fuse, wire, or ground strap."
            elif v <= 5.0:
                verdict, headline, meaning = "soon", f"{v:.2f} Ω — Slight Resistance", "Clean terminals or ground lug and re-test; good grounds should stay under 0.5 Ω."
            else:
                verdict, headline, meaning = "stop", f"{v:.1f} Ω — High Resistance / Corroded Path", "Too much resistance for a wire or ground. Inspect for green corrosion or broken strands."
        elif mode == "amps":
            expected_range = "< 0.050 A (50 mA) asleep"
            ma = round(v * 1000.0)
            if v <= 0.050:
                verdict, headline, meaning = "safe", f"{v:.3f} A ({ma} mA) — Normal Sleep Draw", "Within normal modern-vehicle sleep draw (< 50 mA)."
            elif v <= 0.100:
                verdict, headline, meaning = "soon", f"{v:.3f} A ({ma} mA) — Borderline Draw", "Wait 15 more minutes for modules to sleep; if it stays above 50 mA, check fuses by voltage drop."
            else:
                verdict, headline, meaning = "stop", f"{v:.3f} A ({ma} mA) — Active Parasitic Draw!", "This will drain a battery overnight. Pull or voltage-drop test fuses one by one to isolate the circuit."

    return {
        "mode": m["id"],
        "label": m["label"],
        "dial": m["dial"],
        "expected_red_jack": expected_red,
        "expected_black_jack": expected_black,
        "actual_red_jack": actual_red,
        "actual_black_jack": actual_black,
        "probes_ok": probes_ok,
        "jack_warnings": jack_warnings,
        "power_state": m["power_state"],
        "connection": m["connection"],
        "test_points": m["test_points"],
        "pre_touch_checks": m["pre_touch_checks"],
        "presets": m["presets"],
        "reading": reading_str,
        "parsed": parsed,
        "verdict": verdict,
        "headline": headline,
        "meaning": meaning,
        "expected_range": expected_range,
        "vlm": vlm_check,
        "local_note": LOCAL_NOTE,
    }


def _optional_local_vlm(frame_b64: str, prompt: str) -> Dict[str, Any]:
    """Optional hook to query a user-configured local OpenAI-compatible VLM server (never remote by default)."""
    if not frame_b64:
        return {"used": False, "status": "no_frame", "message": "HUD mode active (no camera snapshot sent)."}
    url = (os.environ.get("SPARK_AUTO_VLM_URL") or "").strip().rstrip("/")
    if not url or url.lower() == "off":
        return {
            "used": False,
            "status": "hook_ready",
            "message": "Frame captured locally. Connect a local vision model via SPARK_AUTO_VLM_URL (e.g. Ollama / llama.cpp) for automatic visual readout.",
        }
    model = (os.environ.get("SPARK_AUTO_VLM_MODEL") or "llava").strip()
    img_url = frame_b64 if frame_b64.startswith("data:") else f"data:image/jpeg;base64,{frame_b64}"
    payload = {
        "model": model,
        "max_tokens": 180,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": img_url}},
                ],
            }
        ],
    }
    req = urllib.request.Request(
        f"{url}/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        text = ((data.get("choices") or [{}])[0].get("message") or {}).get("content", "").strip()
        m = re.search(r"([+-]?\d+(?:\.\d+)?\s*(?:mV|V|kΩ|Ω|mA|A)|\bOL\b)", text, re.I)
        return {
            "used": True,
            "status": "ok",
            "model": model,
            "message": text,
            "extracted_reading": m.group(1) if m else "",
        }
    except (OSError, urllib.error.URLError, ValueError) as e:
        return {"used": False, "status": "error", "message": f"Local VLM unreachable: {e}"}
