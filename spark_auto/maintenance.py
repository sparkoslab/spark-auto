"""Smart mileage tracking, manufacturer maintenance schedules, and aftermarket oil/fluid interval adjuster.

Pure Python standard library only. US units (miles, months).
"""
from __future__ import annotations

import datetime
import math
from typing import Any, Dict, List, Optional, Tuple

# Aftermarket oil & fluid presets (miles, months)
OIL_PRESETS: List[Dict[str, Any]] = [
    {
        "id": "factory_conv",
        "label": "Factory Conventional / Blend (5,000 mi)",
        "brand": "OEM / Conventional",
        "interval_miles": 5000,
        "interval_months": 6,
        "viscosity": "5W-30",
        "filter_note": "Standard OEM oil filter",
    },
    {
        "id": "factory_syn",
        "label": "Factory Full Synthetic (7,500 mi)",
        "brand": "OEM Full Synthetic",
        "interval_miles": 7500,
        "interval_months": 12,
        "viscosity": "0W-20 / 5W-30",
        "filter_note": "OEM or synthetic-media filter",
    },
    {
        "id": "mobil1_ep",
        "label": "Mobil 1 Extended Performance (10,000 mi)",
        "brand": "Mobil 1 Extended Performance",
        "interval_miles": 10000,
        "interval_months": 12,
        "viscosity": "0W-20 / 5W-30",
        "filter_note": "Extended-life synthetic oil filter",
    },
    {
        "id": "pennzoil_up",
        "label": "Pennzoil Ultra Platinum (10,000 mi)",
        "brand": "Pennzoil Ultra Platinum",
        "interval_miles": 10000,
        "interval_months": 12,
        "viscosity": "5W-30",
        "filter_note": "Synthetic-media oil filter",
    },
    {
        "id": "amsoil_xl",
        "label": "Amsoil XL Extended Life (12,000 mi)",
        "brand": "Amsoil XL",
        "interval_miles": 12000,
        "interval_months": 12,
        "viscosity": "5W-30",
        "filter_note": "Amsoil EA or high-efficiency filter",
    },
    {
        "id": "amsoil_sig",
        "label": "Amsoil Signature Series (15,000 mi)",
        "brand": "Amsoil Signature Series",
        "interval_miles": 15000,
        "interval_months": 12,
        "viscosity": "5W-30",
        "filter_note": "Amsoil EaO/Ea15K filter (change filter per spec)",
    },
    {
        "id": "custom",
        "label": "Custom Aftermarket Interval",
        "brand": "Custom",
        "interval_miles": 7500,
        "interval_months": 12,
        "viscosity": "5W-30",
        "filter_note": "Check filter rating matches oil interval",
    },
]

OIL_PRESET_MAP = {p["id"]: p for p in OIL_PRESETS}

SEVERE_DUTY_MODES: List[Dict[str, Any]] = [
    {"id": "normal", "label": "Normal Driving (1.0x)", "multiplier": 1.0, "note": "Mostly highway & moderate temperatures"},
    {"id": "short_trip", "label": "Short Trips / City Traffic (0.85x)", "multiplier": 0.85, "note": "Frequent trips under 5 miles or stop-and-go idling"},
    {"id": "severe", "label": "Severe Duty: Towing / Off-Road / Dust (0.75x)", "multiplier": 0.75, "note": "Towing, hauling, dirt roads, extreme heat or cold"},
    {"id": "heavy", "label": "Heavy Commercial / Track (0.60x)", "multiplier": 0.60, "note": "Sustained high-load or track duty"},
]

SEVERE_MAP = {m["id"]: m for m in SEVERE_DUTY_MODES}

# Built-in manufacturer maintenance baseline intervals
FACTORY_SCHEDULE: List[Dict[str, Any]] = [
    {
        "id": "oil_change",
        "name": "Engine Oil & Filter",
        "category": "oil_change",
        "factory_miles": 5000,
        "factory_months": 6,
        "adjustable_by_oil": True,
        "severe_sensitive": True,
        "part_hint": "oil_filter",
        "keywords": ["oil", "oil change", "synthetic", "5w-30", "0w-20", "amsoil", "mobil 1", "lube"],
        "notes": "Factory baseline; adjusts automatically when you pick aftermarket synthetic oil or severe duty.",
    },
    {
        "id": "tire_rotation",
        "name": "Tire Rotation & Tread Check",
        "category": "tires",
        "factory_miles": 6000,
        "factory_months": 6,
        "adjustable_by_oil": False,
        "severe_sensitive": False,
        "part_hint": "wheel_fl",
        "keywords": ["tire", "rotation", "rotate", "tread", "alignment"],
        "notes": "Evens out tread wear and lets you inspect brake pads and CV boots.",
    },
    {
        "id": "engine_air_filter",
        "name": "Engine Air Filter",
        "category": "air_filter",
        "factory_miles": 15000,
        "factory_months": 18,
        "adjustable_by_oil": False,
        "severe_sensitive": True,
        "part_hint": "air_filter_box",
        "keywords": ["air filter", "engine air", "intake filter"],
        "notes": "Inspect sooner on dusty gravel or jobsite roads.",
    },
    {
        "id": "cabin_air_filter",
        "name": "Cabin Air Filter",
        "category": "cabin_filter",
        "factory_miles": 15000,
        "factory_months": 12,
        "adjustable_by_oil": False,
        "severe_sensitive": False,
        "part_hint": "",
        "keywords": ["cabin filter", "cabin air", "hvac filter"],
        "notes": "Keeps A/C airflow strong and cuts down blower motor strain.",
    },
    {
        "id": "brake_fluid",
        "name": "Brake Inspection & Fluid Flush",
        "category": "brakes",
        "factory_miles": 30000,
        "factory_months": 24,
        "adjustable_by_oil": False,
        "severe_sensitive": True,
        "part_hint": "front_brake_rotor_l",
        "keywords": ["brake", "brake fluid", "brake pad", "rotor", "caliper"],
        "notes": "Brake fluid absorbs moisture over time even at low mileage.",
    },
    {
        "id": "diff_fluid",
        "name": "Differential / Transfer Case Fluid",
        "category": "diff_fluid",
        "factory_miles": 50000,
        "factory_months": 48,
        "adjustable_by_oil": False,
        "severe_sensitive": True,
        "part_hint": "rear_differential",
        "keywords": ["diff", "differential", "transfer case", "gear oil", "axle fluid"],
        "notes": "Critical for towing, 4x4, or water crossings.",
    },
    {
        "id": "trans_fluid",
        "name": "Transmission Fluid & Filter",
        "category": "transmission",
        "factory_miles": 60000,
        "factory_months": 48,
        "adjustable_by_oil": False,
        "severe_sensitive": True,
        "part_hint": "transmission",
        "keywords": ["transmission", "atf", "trans fluid", "gearbox"],
        "notes": "Drain-and-fill protects solenoids and clutches far past factory lifetime claims.",
    },
    {
        "id": "coolant_flush",
        "name": "Coolant Drain & Refill",
        "category": "coolant",
        "factory_miles": 60000,
        "factory_months": 60,
        "adjustable_by_oil": False,
        "severe_sensitive": False,
        "part_hint": "radiator",
        "keywords": ["coolant", "antifreeze", "radiator flush", "thermostat"],
        "notes": "Prevents corrosion inside the water pump, heater core, and head gaskets.",
    },
    {
        "id": "serpentine_belt",
        "name": "Serpentine / Drive Belt",
        "category": "belt",
        "factory_miles": 60000,
        "factory_months": 60,
        "adjustable_by_oil": False,
        "severe_sensitive": False,
        "part_hint": "serpentine_belt",
        "keywords": ["belt", "serpentine", "drive belt", "tensioner"],
        "notes": "Check ribs for cracking, glazing, or chirping pulleys.",
    },
    {
        "id": "spark_plugs",
        "name": "Spark Plugs (Iridium / Platinum)",
        "category": "spark_plugs",
        "factory_miles": 100000,
        "factory_months": 96,
        "adjustable_by_oil": False,
        "severe_sensitive": False,
        "part_hint": "spark_plugs",
        "keywords": ["spark plug", "plugs", "ignition tune"],
        "notes": "60,000 mi for copper/turbo engines; 100,000 mi for most iridium plugs.",
    },
]

DUE_SOON_MILES = 1000
DUE_SOON_DAYS = 30
DEFAULT_MILES_PER_MONTH = 1000.0


def default_oil_spec() -> Dict[str, Any]:
    base = dict(OIL_PRESET_MAP["factory_conv"])
    return {
        "preset_id": base["id"],
        "label": base["label"],
        "brand": base["brand"],
        "interval_miles": base["interval_miles"],
        "interval_months": base["interval_months"],
        "viscosity": base["viscosity"],
        "filter_note": base["filter_note"],
        "severe_mode": "normal",
        "severe_multiplier": 1.0,
        "fluid_overrides": {},
    }


def normalize_oil_spec(raw: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    spec = default_oil_spec()
    if not isinstance(raw, dict):
        return spec
    preset_id = str(raw.get("preset_id") or spec["preset_id"])
    if preset_id in OIL_PRESET_MAP and preset_id != "custom":
        p = OIL_PRESET_MAP[preset_id]
        spec.update(
            preset_id=preset_id,
            label=str(raw.get("label") or p["label"]),
            brand=str(raw.get("brand") or p["brand"]),
            interval_miles=int(raw.get("interval_miles") or p["interval_miles"]),
            interval_months=int(raw.get("interval_months") or p["interval_months"]),
            viscosity=str(raw.get("viscosity") or p["viscosity"]),
            filter_note=str(raw.get("filter_note") or p["filter_note"]),
        )
    else:
        spec["preset_id"] = "custom"
        im = _clamp_int(raw.get("interval_miles"), 1000, 30000, 7500)
        mo = _clamp_int(raw.get("interval_months"), 1, 36, 12)
        brand = str(raw.get("brand") or "Custom Full Synthetic").strip()[:80]
        spec.update(
            label=str(raw.get("label") or f"{brand} ({im:,} mi)").strip()[:100],
            brand=brand,
            interval_miles=im,
            interval_months=mo,
            viscosity=str(raw.get("viscosity") or "5W-30").strip()[:24],
            filter_note=str(raw.get("filter_note") or "Match filter rating to oil interval").strip()[:120],
        )
    # Also allow explicit interval override even on a preset
    if raw.get("interval_miles") is not None:
        spec["interval_miles"] = _clamp_int(raw.get("interval_miles"), 1000, 30000, spec["interval_miles"])
    if raw.get("interval_months") is not None:
        spec["interval_months"] = _clamp_int(raw.get("interval_months"), 1, 36, spec["interval_months"])

    severe_mode = str(raw.get("severe_mode") or "normal")
    if severe_mode in SEVERE_MAP:
        spec["severe_mode"] = severe_mode
        spec["severe_multiplier"] = float(SEVERE_MAP[severe_mode]["multiplier"])
    else:
        try:
            mult = float(raw.get("severe_multiplier", 1.0))
        except (TypeError, ValueError):
            mult = 1.0
        spec["severe_mode"] = "severe" if mult < 0.99 else "normal"
        spec["severe_multiplier"] = max(0.5, min(1.0, round(mult, 2)))

    overrides: Dict[str, int] = {}
    if isinstance(raw.get("fluid_overrides"), dict):
        valid_ids = {item["id"] for item in FACTORY_SCHEDULE}
        for k, v in raw["fluid_overrides"].items():
            if k in valid_ids and v not in (None, ""):
                overrides[k] = _clamp_int(v, 1000, 150000, 0)
                if overrides[k] == 0:
                    del overrides[k]
    spec["fluid_overrides"] = overrides
    return spec


def _clamp_int(val: Any, lo: int, hi: int, default: int) -> int:
    try:
        n = int(str(val).replace(",", "").strip())
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, n))


def _add_months(d: datetime.date, months: int) -> datetime.date:
    y = d.year + (d.month - 1 + months) // 12
    m = (d.month - 1 + months) % 12 + 1
    day = min(d.day, [31, 29 if (y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1])
    return datetime.date(y, m, day)


def _match_last_service(item: Dict[str, Any], entries: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    cat = item["category"]
    kws = item["keywords"]
    best: Optional[Dict[str, Any]] = None
    for e in entries:
        if e.get("type") not in ("maintenance", "repair"):
            continue
        ecat = str(e.get("category") or "").lower()
        hay = (str(e.get("title") or "") + " " + str(e.get("notes") or "")).lower()
        if ecat == cat or any(kw in hay for kw in kws):
            if best is None or (str(e.get("date") or ""), e.get("miles") or 0) > (str(best.get("date") or ""), best.get("miles") or 0):
                best = e
    return best


def compute_schedule(
    mileage: int,
    oil_spec: Optional[Dict[str, Any]],
    entries: List[Dict[str, Any]],
    today: Optional[datetime.date] = None,
) -> Dict[str, Any]:
    """Compute next-due mileage, estimated due date, and status for every maintenance item."""
    now = today or datetime.date.today()
    spec = normalize_oil_spec(oil_spec)
    odo = max(0, int(mileage or 0))
    mult = float(spec["severe_multiplier"])
    overrides = spec.get("fluid_overrides") or {}

    items_out: List[Dict[str, Any]] = []
    counts = {"overdue": 0, "due_soon": 0, "ok": 0}

    for item in FACTORY_SCHEDULE:
        iid = item["id"]
        factory_mi = item["factory_miles"]
        factory_mo = item["factory_months"]

        if iid in overrides:
            base_mi = overrides[iid]
            base_mo = factory_mo
            adjusted = True
            source_label = "Custom fluid override"
        elif item["adjustable_by_oil"]:
            base_mi = spec["interval_miles"]
            base_mo = spec["interval_months"]
            adjusted = (spec["preset_id"] != "factory_conv") or (base_mi != factory_mi)
            source_label = spec["brand"]
        else:
            base_mi = factory_mi
            base_mo = factory_mo
            adjusted = False
            source_label = "Factory schedule"

        if item["severe_sensitive"] and mult < 0.999:
            eff_mi = int(round((base_mi * mult) / 250.0) * 250)
            eff_mo = max(3, int(round(base_mo * mult)))
            adjusted = True
        else:
            eff_mi = base_mi
            eff_mo = base_mo

        last = _match_last_service(item, entries)
        last_miles: Optional[int] = None
        last_date_str: Optional[str] = None
        if last:
            if last.get("miles") is not None:
                last_miles = int(last["miles"])
            if last.get("date"):
                last_date_str = str(last["date"])[:10]

        if last_miles is not None:
            next_due_miles = last_miles + eff_mi
        else:
            # Estimate from current odometer milestone
            completed_cycles = odo // eff_mi
            next_due_miles = (completed_cycles + 1) * eff_mi
            # If we are just past a major milestone and never logged it (within 15% past), flag it as overdue!
            prev_milestone = completed_cycles * eff_mi
            if prev_milestone > 0 and (odo - prev_milestone) <= max(1500, int(eff_mi * 0.15)):
                next_due_miles = prev_milestone

        miles_remaining = next_due_miles - odo

        next_due_date: Optional[str] = None
        days_remaining: Optional[int] = None
        if last_date_str:
            try:
                ld = datetime.date.fromisoformat(last_date_str)
                nd = _add_months(ld, eff_mo)
                next_due_date = nd.isoformat()
                days_remaining = (nd - now).days
            except ValueError:
                pass
        if next_due_date is None:
            # Estimate alert date from remaining miles at ~1,000 mi/mo
            est_days = int(round((miles_remaining / DEFAULT_MILES_PER_MONTH) * 30.0))
            nd = now + datetime.timedelta(days=est_days)
            next_due_date = nd.isoformat()
            days_remaining = est_days

        if miles_remaining <= 0 or (last_date_str and days_remaining is not None and days_remaining <= 0):
            status = "overdue"
            urgency = "stop"
        elif miles_remaining <= DUE_SOON_MILES or (last_date_str and days_remaining is not None and days_remaining <= DUE_SOON_DAYS):
            status = "due_soon"
            urgency = "soon"
        else:
            status = "ok"
            urgency = "safe"

        counts[status] += 1
        items_out.append(
            {
                "id": iid,
                "name": item["name"],
                "category": item["category"],
                "factory_miles": factory_mi,
                "factory_months": factory_mo,
                "effective_miles": eff_mi,
                "effective_months": eff_mo,
                "adjusted": adjusted,
                "source_label": source_label,
                "severe_applied": item["severe_sensitive"] and mult < 0.999,
                "last_miles": last_miles,
                "last_date": last_date_str,
                "last_title": last.get("title") if last else None,
                "next_due_miles": next_due_miles,
                "miles_remaining": miles_remaining,
                "next_due_date": next_due_date,
                "days_remaining": days_remaining,
                "status": status,
                "urgency": urgency,
                "part_hint": item["part_hint"],
                "notes": item["notes"],
            }
        )

    order = {"overdue": 0, "due_soon": 1, "ok": 2}
    items_out.sort(key=lambda r: (order[r["status"]], r["miles_remaining"]))

    return {
        "mileage": odo,
        "oil_spec": spec,
        "counts": counts,
        "items": items_out,
        "presets": OIL_PRESETS,
        "severe_modes": SEVERE_DUTY_MODES,
    }
