"""Unit & integration tests for all 6 Spark Auto features:
1. Multi-vehicle Vehicles garage -> 3D switching
2. Local Mic Acoustic Issue Listener (audio_diag)
3. Live Camera Mechanic Co-Pilot: Wrench Direction + Multimeter Probe Coach (cam_copilot)
4. Smart Mileage (manual + OBD-II PID 0xA6/0x31) & Manufacturer Maintenance Alerts
5. Aftermarket Oil / Fluid Interval Adjuster + Severe-Duty Multipliers
6. Local Maintenance Records, Photo/PDF Receipt Vault & 1-Click Export
"""
from __future__ import annotations

import asyncio
import base64
import http.client
import io
import json
import math
import struct
import wave

import pytest

from spark_auto import audio_diag, cam_copilot, maintenance, obd


def call(s, path, body=None):
    c = http.client.HTTPConnection("127.0.0.1", s.server_port, timeout=20)
    h = {"Host": "localhost:%d" % s.server_port}
    if body is not None:
        h["Content-Type"] = "application/json"
    c.request("POST" if body is not None else "GET", path, json.dumps(body) if body is not None else None, h)
    r = c.getresponse()
    raw = r.read()
    ct = r.getheader("Content-Type") or ""
    return r.status, (json.loads(raw) if ct.startswith("application/json") else raw), dict(r.getheaders())


# ---------- Feature 1: Multi-Vehicle Garage ----------
def test_multi_vehicle_garage_crud_and_select(run):
    s = run()
    st, g, _ = call(s, "/api/vehicles")
    assert st == 200 and len(g["vehicles"]) >= 1
    assert g["current"] == "demo-pickup"

    # Add a second vehicle with full metadata + aftermarket oil spec
    st, added, _ = call(
        s,
        "/api/vehicles",
        dict(
            year=2022,
            make="Ford",
            model="F-150",
            trim="XLT 4x4",
            engine="3.5L EcoBoost V6",
            vin="1FTFW1E80NFAKE999",
            plate="TX-8842",
            mileage=42500,
            oil_spec=dict(preset_id="amsoil_sig", severe_mode="severe"),
            folder_id="demo-pickup",
            select=True,
        ),
    )
    assert st == 200 and added["ok"]
    vid = added["vehicle"]["id"]
    assert added["vehicle"]["mileage"] == 42500
    assert added["vehicle"]["oil_spec"]["interval_miles"] == 15000

    # Verify garage lists both vehicles and active car switched cleanly
    st, g2, _ = call(s, "/api/vehicles")
    assert st == 200 and len(g2["vehicles"]) == 2 and g2["current"] == vid

    # Switch back via /api/vehicles/select and verify start payload updates
    st, sel, _ = call(s, "/api/vehicles/select", dict(id="demo-pickup"))
    assert st == 200 and sel["start"]["car"]["id"] == "demo-pickup"


# ---------- Feature 2: Mic Acoustic Issue Listener ----------
@pytest.mark.parametrize(
    "profile_id,expected_urgency",
    [
        ("rod_knock", "stop"),
        ("belt_squeal", "soon"),
        ("bearing_hum", "soon"),
        ("misfire_cadence", "soon"),
        ("vacuum_hiss", "soon"),
        ("brake_grind", "stop"),
        ("healthy_idle", "safe"),
    ],
)
def test_audio_diag_all_profiles(profile_id, expected_urgency):
    res = audio_diag.analyze_request({"profile": profile_id, "rpm": 800})
    assert res["top"]["id"] == profile_id
    assert res["top"]["urgency"] == expected_urgency
    assert res["top"]["confidence"] >= 60
    assert res["local_only"] is True
    assert "zero audio" in res["disclaimer"].lower()


def test_audio_diag_real_pcm_and_wav(run):
    # Synthesize a real 3600 Hz narrowband belt-squeal WAV in memory and pass through pure-Python FFT
    sr = 24000
    n = sr // 2
    samples = [0.65 * math.sin(2.0 * math.pi * 3600.0 * i / sr) for i in range(n)]
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(struct.pack("<%dh" % n, *[int(max(-1, min(1, v)) * 32000) for v in samples]))
    wav_b64 = base64.b64encode(buf.getvalue()).decode("ascii")

    s = run()
    st, res, _ = call(s, "/api/audio/analyze", dict(wav_base64=wav_b64))
    assert st == 200
    assert res["top"]["id"] == "belt_squeal"
    assert 3450 <= res["dominant_hz"] <= 3750
    assert res["simulated"] is False


# ---------- Feature 3: Camera Co-Pilot (Wrench + Multimeter) ----------
def test_wrench_direction_orientations_and_left_hand(run):
    s = run()
    # Standard facing you, RH thread, loosen = CCW (handle at 12 -> pull LEFT)
    st, r1, _ = call(s, "/api/copilot/wrench", dict(orientation="facing", left_hand=False, goal="loosen", handle_clock=12))
    assert st == 200 and r1["active_dir"] == "CCW" and r1["pull_12_oclock"] == "LEFT"

    # Rear-facing (mirrored) flips loosen to CW (handle at 12 -> pull RIGHT)
    st, r2, _ = call(s, "/api/copilot/wrench", dict(orientation="rear_facing", left_hand=False, goal="loosen", handle_clock=12))
    assert st == 200 and r2["active_dir"] == "CW" and r2["pull_12_oclock"] == "RIGHT"
    assert any("REAR-FACING" in w for w in r2["warnings"])

    # Rear-facing + Left-hand thread double-flips back to CCW!
    st, r3, _ = call(s, "/api/copilot/wrench", dict(orientation="rear_facing", left_hand=True, goal="loosen", handle_clock=6))
    assert st == 200 and r3["active_dir"] == "CCW" and r3["pull_6_oclock"] == "RIGHT"
    assert any("LEFT-HAND" in w for w in r3["warnings"])

    # Local VLM hook safely reports ready when frame passed and SPARK_AUTO_VLM_URL unset
    st, r4, _ = call(s, "/api/copilot/wrench", dict(orientation="upside_down", frame_b64="data:image/jpeg;base64,AAAA"))
    assert st == 200 and r4["vlm"]["status"] == "hook_ready"


def test_multimeter_probe_coach_and_short_guard(run):
    s = run()
    # Healthy 12.64V battery reading
    st, r1, _ = call(s, "/api/copilot/multimeter", dict(mode="dc_v", reading="12.64 V", target="battery", red_jack_actual="V/Ω/mA"))
    assert st == 200 and r1["probes_ok"] is True and r1["verdict"] == "safe"

    # DEAD SHORT GUARD: Red lead left in 10A jack during DC Volts test!
    st, r2, _ = call(s, "/api/copilot/multimeter", dict(mode="dc_v", reading="12.64 V", red_jack_actual="10A"))
    assert st == 200 and r2["probes_ok"] is False and r2["verdict"] == "stop"
    assert any("DEAD SHORT" in w for w in r2["jack_warnings"])

    # Ohms open circuit OL
    st, r3, _ = call(s, "/api/copilot/multimeter", dict(mode="ohms", reading="OL", target="solenoid"))
    assert st == 200 and r3["verdict"] == "stop" and "Open Circuit" in r3["headline"]

    # Parasitic draw 0.18A in 10A jack -> flags drain
    st, r4, _ = call(s, "/api/copilot/multimeter", dict(mode="amps", reading="0.18 A", target="parasitic", red_jack_actual="10A"))
    assert st == 200 and r4["probes_ok"] is True and r4["verdict"] == "stop" and "180 mA" in r4["headline"]


# ---------- Features 4 & 5: OBD Mileage + Maintenance Alerts + Aftermarket Oil Adjuster ----------
def test_obd_odometer_pid_0xA6_and_maintenance_recalc(run):
    # Verify PID 0xA6 odometer decodes in DemoCar & real decoder
    full = asyncio.run(obd.Elm(obd.DemoCar(0).ask).full())
    assert full["odometer_mi"] == 82450
    assert full["miles_since_clear"] is not None

    s = run()
    # Log an oil change at 75,000 mi, then set mileage to 82,450 mi
    st, _, _ = call(s, "/api/log", dict(date="2026-09-01", type="maintenance", category="oil_change", miles="75000", title="Oil Change"))
    assert st == 200
    st, m1, _ = call(s, "/api/vehicles/mileage", dict(vehicle_id="demo-pickup", mileage=82450, source="obd_0xA6"))
    assert st == 200 and m1["vehicle"]["mileage"] == 82450 and m1["vehicle"]["mileage_source"] == "obd_0xA6"

    # Under factory 5,000 mi oil spec, 75,000 + 5,000 = 80,000 -> OVERDUE at 82,450 mi!
    oil_factory = next(x for x in m1["items"] if x["id"] == "oil_change")
    assert oil_factory["status"] == "overdue" and oil_factory["next_due_miles"] == 80000

    # Switch to Amsoil Signature Series (15,000 mi) -> 75,000 + 15,000 = 90,000 -> OK (7,550 mi remaining)!
    st, m2, _ = call(s, "/api/maintenance/oil", dict(vehicle_id="demo-pickup", preset_id="amsoil_sig", severe_mode="normal"))
    assert st == 200
    oil_amsoil = next(x for x in m2["items"] if x["id"] == "oil_change")
    assert oil_amsoil["effective_miles"] == 15000 and oil_amsoil["next_due_miles"] == 90000 and oil_amsoil["status"] == "ok"

    # Apply Severe-Duty 0.75x multiplier -> 15,000 * 0.75 = 11,250 mi -> next due 86,250 mi!
    st, m3, _ = call(s, "/api/maintenance/oil", dict(vehicle_id="demo-pickup", preset_id="amsoil_sig", severe_mode="severe"))
    assert st == 200
    oil_sev = next(x for x in m3["items"] if x["id"] == "oil_change")
    assert oil_sev["effective_miles"] == 11250 and oil_sev["next_due_miles"] == 86250 and oil_sev["severe_applied"] is True

    # 1-click Mark Done resets next due to 82,450 + 11,250 = 93,700 mi
    st, m4, _ = call(s, "/api/maintenance/complete", dict(vehicle_id="demo-pickup", item_id="oil_change"))
    assert st == 200
    oil_done = next(x for x in m4["items"] if x["id"] == "oil_change")
    assert oil_done["next_due_miles"] == 93700 and oil_done["status"] == "ok"


# ---------- Feature 6: Local Receipt Vault & 1-Click Export ----------
def test_receipt_vault_and_service_history_export(run):
    s = run()
    tiny_png = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
    st, res, _ = call(
        s,
        "/api/log",
        dict(
            date="2026-11-10",
            type="maintenance",
            category="brakes",
            miles="82100",
            shop="Local Brake Shop",
            cost_usd="245.50",
            title="Front Brake Pads & Rotors",
            notes="Ceramic pads + DOT 4 bleed",
            receipt=dict(filename="brake-receipt.png", mime_type="image/png", data_base64=tiny_png),
        ),
    )
    assert st == 200 and res["ok"]
    assert len(res["entry"]["receipts"]) == 1
    rec_url = res["entry"]["receipts"][0]["url"]

    # Retrieve receipt locally
    st, raw, hdrs = call(s, rec_url)
    assert st == 200 and raw.startswith(b"\x89PNG")
    assert hdrs.get("Content-Type", "").startswith("image/png")

    # Export JSON & HTML resale/warranty reports
    st, exp_json, hdrs_j = call(s, "/api/export?vehicle_id=demo-pickup&format=json")
    assert st == 200 and exp_json["entry_count"] >= 1 and exp_json["total_cost_usd"] == 245.5
    assert "attachment;" in hdrs_j.get("Content-Disposition", "")

    st, exp_html, hdrs_h = call(s, "/api/export?vehicle_id=demo-pickup&format=html")
    assert st == 200 and b"Front Brake Pads" in exp_html and b"$245.50" in exp_html
    assert "attachment;" in hdrs_h.get("Content-Disposition", "")
