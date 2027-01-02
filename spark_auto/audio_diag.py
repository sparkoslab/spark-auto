"""Local acoustic issue listener: pure-Python FFT spectral & cadence diagnostic module.

100% local, zero cloud upload, standard library only.
Flags rod knock, belt squeal, bearing hum, misfire cadence, vacuum hiss, and brake grind.
"""
from __future__ import annotations

import base64
import io
import math
import struct
import wave
from typing import Any, Dict, List, Optional, Sequence, Tuple

DISCLAIMER = (
    "100% local on your device — zero audio is uploaded anywhere. "
    "Acoustic screening is a starting clue, not a certified mechanic inspection."
)

SIGNATURES: List[Dict[str, Any]] = [
    {
        "id": "rod_knock",
        "name": "Rod Knock (Bottom-End Impulse)",
        "urgency": "stop",
        "band_hz": [80, 450],
        "cadence_hz": [6.0, 35.0],
        "part_hint": "engine_block",
        "summary": "Sharp, rhythmic low-mid metallic knock that tracks engine RPM (roughly 0.5x crank speed).",
        "check_first": [
            "Shut the engine off and check engine oil level and metal glitter on the dipstick.",
            "Do not rev the engine or drive it until oil pressure and rod bearings are checked.",
            "Listen with a mechanic stethoscope near the oil pan vs upper valve cover to separate rod knock from lifter tick.",
        ],
    },
    {
        "id": "belt_squeal",
        "name": "Serpentine Belt Squeal",
        "urgency": "soon",
        "band_hz": [2200, 5800],
        "cadence_hz": [0.0, 8.0],
        "part_hint": "serpentine_belt",
        "summary": "High-pitched tonal screech (2.2–5.8 kHz), loudest at cold start, A/C engagement, or steering lock.",
        "check_first": [
            "Inspect belt ribs for glazing, cracks, oil contamination, or missing chunks.",
            "Check automatic belt tensioner alignment and spin idler/alternator pulleys by hand with engine off.",
            "Verify A/C compressor clutch and power-steering pulley spin freely without binding.",
        ],
    },
    {
        "id": "bearing_hum",
        "name": "Wheel / Hub Bearing Hum",
        "urgency": "soon",
        "band_hz": [120, 380],
        "cadence_hz": [0.0, 4.0],
        "part_hint": "wheel_fl",
        "summary": "Steady speed-linked low-frequency drone or growl (120–380 Hz) that changes pitch when swerving left or right.",
        "check_first": [
            "Note whether the hum gets louder turning left (points to right-side hub) or turning right (left-side hub).",
            "Safely lift the wheel on jack stands and rock the tire at 12 and 6 o'clock for hub play.",
            "Spin the wheel by hand and feel the coil spring for roughness.",
        ],
    },
    {
        "id": "misfire_cadence",
        "name": "Misfire / Lumpy Exhaust Cadence",
        "urgency": "soon",
        "band_hz": [40, 180],
        "cadence_hz": [4.0, 15.0],
        "part_hint": "spark_plugs",
        "summary": "Uneven low-frequency puffing or stumbling rhythm at idle or under load.",
        "check_first": [
            "Run an OBD-II scan for P0300–P0308 cylinder misfire codes.",
            "Inspect spark plugs, ignition coil boots, and fuel injector connectors.",
            "Check for flashing check-engine light (if flashing, reduce load immediately to protect the catalytic converter).",
        ],
    },
    {
        "id": "vacuum_hiss",
        "name": "Vacuum / Intake Leak Hiss",
        "urgency": "soon",
        "band_hz": [4500, 11000],
        "cadence_hz": [0.0, 3.0],
        "part_hint": "evap_purge_valve",
        "summary": "Continuous broadband high-frequency air hiss (4.5–11 kHz) near the intake manifold or hoses.",
        "check_first": [
            "Inspect rubber intake boots, PCV hose, brake booster line, and EVAP purge lines for splits or loose clamps.",
            "Check OBD-II fuel trims (STFT/LTFT > +10% at idle that drop at 2,500 rpm confirm a vacuum leak).",
            "Listen closely along intake gasket seams with a safe length of hose or smoke tester.",
        ],
    },
    {
        "id": "brake_grind",
        "name": "Metal-on-Metal Brake Grind",
        "urgency": "stop",
        "band_hz": [1200, 4200],
        "cadence_hz": [1.0, 10.0],
        "part_hint": "front_brake_rotor_l",
        "summary": "Harsh broadband metallic scraping (1.2–4.2 kHz) during braking or wheel rotation.",
        "check_first": [
            "Stop driving and inspect inner and outer brake pad thickness through the wheel spokes or with the wheel off.",
            "Look for deep scoring grooves on both rotor faces and check caliper slide pins for seizing.",
            "Check for a bent brake dust shield rubbing against the rotor.",
        ],
    },
    {
        "id": "healthy_idle",
        "name": "Smooth Normal Idle (No Fault Signature)",
        "urgency": "safe",
        "band_hz": [60, 260],
        "cadence_hz": [0.0, 3.0],
        "part_hint": "engine_block",
        "summary": "Balanced low-level combustion hum with no sharp knock impulses, tonal squeal, hiss, or grind.",
        "check_first": [
            "No abnormal acoustic signature detected in this sample.",
            "If the noise only happens under load or braking, record safely with a helper or try another test spot.",
        ],
    },
]

SIG_MAP = {s["id"]: s for s in SIGNATURES}


def _next_pow2(n: int) -> int:
    p = 1
    while p < n:
        p <<= 1
    return p


def _fft_radix2(x: List[complex]) -> List[complex]:
    """Iterative Cooley-Tukey radix-2 FFT in pure Python."""
    n = len(x)
    if n <= 1:
        return x
    # Bit-reversal permutation
    out = list(x)
    j = 0
    for i in range(1, n):
        bit = n >> 1
        while j & bit:
            j ^= bit
            bit >>= 1
        j ^= bit
        if i < j:
            out[i], out[j] = out[j], out[i]
    length = 2
    while length <= n:
        half = length >> 1
        ang = -2.0 * math.pi / length
        wlen = complex(math.cos(ang), math.sin(ang))
        for i in range(0, n, length):
            w = 1.0 + 0.0j
            for k in range(half):
                u = out[i + k]
                v = out[i + k + half] * w
                out[i + k] = u + v
                out[i + k + half] = u - v
                w *= wlen
        length <<= 1
    return out


def pcm_to_spectrum(samples: Sequence[float], sample_rate: int = 24000, fft_size: int = 1024) -> Tuple[List[float], float, float, float]:
    """Compute magnitude spectrum in dB, dominant envelope cadence Hz, crest factor, and cadence jitter."""
    if not samples:
        return [-90.0] * (fft_size // 2), 0.0, 1.0, 0.0
    n_fft = _next_pow2(max(256, min(2048, int(fft_size))))
    half = n_fft // 2
    # Average Welch-style frames
    hop = max(128, n_fft // 2)
    frames = max(1, (len(samples) - n_fft) // hop + 1)
    acc = [0.0] * half
    win = [0.5 * (1.0 - math.cos(2.0 * math.pi * i / (n_fft - 1))) for i in range(n_fft)]

    for f_idx in range(min(frames, 12)):
        start = f_idx * hop
        seg = list(samples[start : start + n_fft])
        if len(seg) < n_fft:
            seg.extend([0.0] * (n_fft - len(seg)))
        mean = sum(seg) / n_fft
        buf = [complex((seg[i] - mean) * win[i], 0.0) for i in range(n_fft)]
        spec = _fft_radix2(buf)
        for k in range(half):
            mag = abs(spec[k]) / (n_fft * 0.5)
            acc[k] += mag

    cnt = float(min(frames, 12))
    spectrum_db = [round(20.0 * math.log10(max(1e-6, acc[k] / cnt)), 2) for k in range(half)]

    # Envelope & crest factor
    abs_s = [abs(v) for v in samples]
    rms = math.sqrt(sum(v * v for v in samples) / max(1, len(samples)))
    peak = max(abs_s) if abs_s else 0.0
    crest = round(peak / max(1e-6, rms), 2)

    # Simple 5ms RMS envelope for cadence (3–40 Hz)
    env_step = max(1, int(sample_rate * 0.005))
    env = [
        math.sqrt(sum(v * v for v in samples[i : i + env_step]) / max(1, min(env_step, len(samples) - i)))
        for i in range(0, len(samples), env_step)
    ]
    env_rate = sample_rate / float(env_step)
    cadence_hz = 0.0
    jitter = 0.0
    if len(env) >= 16:
        e_mean = sum(env) / len(env)
        ec = [v - e_mean for v in env]
        e_var = sum(v * v for v in ec)
        if e_var > 1e-9:
            min_lag = max(1, int(env_rate / 40.0))
            max_lag = min(len(ec) // 2, int(env_rate / 3.0))
            best_lag, best_r = 0, 0.0
            for lag in range(min_lag, max(min_lag + 1, max_lag)):
                r = sum(ec[i] * ec[i + lag] for i in range(len(ec) - lag)) / e_var
                if r > best_r:
                    best_r, best_lag = r, lag
            if best_r > 0.22 and best_lag > 0:
                cadence_hz = round(env_rate / float(best_lag), 1)
            # Estimate irregularity (jitter) from envelope peak spacing
            thresh = e_mean + 0.6 * math.sqrt(e_var / len(ec))
            peaks = [i for i in range(1, len(env) - 1) if env[i] > thresh and env[i] >= env[i - 1] and env[i] >= env[i + 1]]
            if len(peaks) >= 4:
                gaps = [peaks[i + 1] - peaks[i] for i in range(len(peaks) - 1)]
                gm = sum(gaps) / len(gaps)
                if gm > 0:
                    gstd = math.sqrt(sum((g - gm) ** 2 for g in gaps) / len(gaps))
                    jitter = round(min(1.0, gstd / gm), 2)

    return spectrum_db, cadence_hz, crest, jitter


def decode_wav_base64(wav_b64: str) -> Tuple[List[float], int]:
    raw = base64.b64decode(wav_b64)
    with wave.open(io.BytesIO(raw), "rb") as wf:
        sr = wf.getframerate()
        ch = wf.getnchannels()
        sw = wf.getsampwidth()
        n = min(wf.getnframes(), sr * 4)
        frames = wf.readframes(n)
    if sw == 2:
        vals = struct.unpack("<%dh" % (len(frames) // 2), frames)
        mono = [vals[i] / 32768.0 for i in range(0, len(vals), ch)]
    elif sw == 1:
        mono = [(b - 128) / 128.0 for b in frames[::ch]]
    else:
        raise ValueError("Unsupported WAV bit depth; use 8-bit or 16-bit PCM WAV.")
    return mono, sr


def _band_stats(spectrum_db: Sequence[float], sample_rate: int, lo_hz: float, hi_hz: float) -> Tuple[float, float, float, float]:
    """Return (mean_db, peak_db, peak_hz, flatness_0_1) for a frequency band."""
    n = len(spectrum_db)
    if n == 0 or sample_rate <= 0:
        return -90.0, -90.0, 0.0, 0.0
    nyq = sample_rate / 2.0
    i0 = max(1, int(lo_hz / nyq * n))
    i1 = min(n, max(i0 + 1, int(hi_hz / nyq * n)))
    sl = list(spectrum_db[i0:i1])
    if not sl:
        return -90.0, -90.0, lo_hz, 0.0
    mean_db = sum(sl) / len(sl)
    peak_db = max(sl)
    peak_idx = i0 + sl.index(peak_db)
    peak_hz = round(peak_idx / float(n) * nyq, 1)
    # Spectral flatness proxy: narrow peak -> low flatness; hiss/grind -> high flatness
    lin = [10.0 ** (max(-100.0, v) / 20.0) for v in sl]
    arith = sum(lin) / len(lin)
    geom = math.exp(sum(math.log(max(1e-9, v)) for v in lin) / len(lin))
    flatness = round(min(1.0, geom / max(1e-9, arith)), 3)
    return round(mean_db, 2), round(peak_db, 2), peak_hz, flatness


def generate_profile_spectrum(profile_id: str, rpm: int = 750, bins: int = 256, sample_rate: int = 24000) -> Dict[str, Any]:
    """Generate a realistic deterministic FFT dB spectrum + envelope metrics for demo/testing."""
    nyq = sample_rate / 2.0
    spec: List[float] = []
    for i in range(bins):
        f = (i / float(bins)) * nyq
        # Base engine noise floor gently sloping down
        base = -68.0 - 0.0012 * f + 1.4 * math.sin(i * 1.7)
        if profile_id == "rod_knock":
            bump = 32.0 * math.exp(-((f - 230.0) / 115.0) ** 2) + 16.0 * math.exp(-((f - 460.0) / 140.0) ** 2)
            base += bump
        elif profile_id == "belt_squeal":
            bump = 46.0 * math.exp(-((f - 3650.0) / 95.0) ** 2) + 22.0 * math.exp(-((f - 7300.0) / 160.0) ** 2)
            base += bump
        elif profile_id == "bearing_hum":
            bump = 34.0 * math.exp(-((f - 210.0) / 55.0) ** 2) + 12.0 * math.exp(-((f - 420.0) / 80.0) ** 2)
            base += bump
        elif profile_id == "misfire_cadence":
            bump = 30.0 * math.exp(-((f - 95.0) / 55.0) ** 2) + 14.0 * math.exp(-((f - 180.0) / 70.0) ** 2)
            base += bump
        elif profile_id == "vacuum_hiss":
            if 4400.0 <= f <= 11200.0:
                base += 34.0 + 1.8 * math.cos(i * 2.3)
        elif profile_id == "brake_grind":
            if 1150.0 <= f <= 4400.0:
                base += 36.0 + 3.2 * math.sin(i * 3.1)
        else:
            # healthy_idle
            base += 11.0 * math.exp(-((f - 110.0) / 80.0) ** 2)
        spec.append(round(max(-95.0, min(-4.0, base)), 2))

    meta = {
        "rod_knock": (round(max(6.0, rpm / 120.0), 1), 5.6, 0.08),
        "belt_squeal": (1.5, 2.3, 0.12),
        "bearing_hum": (0.0, 1.7, 0.05),
        "misfire_cadence": (round(max(5.0, rpm / 100.0), 1), 3.4, 0.62),
        "vacuum_hiss": (0.0, 1.5, 0.06),
        "brake_grind": (4.2, 3.8, 0.38),
        "healthy_idle": (0.0, 1.6, 0.08),
    }
    cadence_hz, crest, jitter = meta.get(profile_id, (0.0, 1.6, 0.08))
    return {
        "profile": profile_id,
        "sample_rate": sample_rate,
        "fft_size": bins * 2,
        "rpm": rpm,
        "spectrum_db": spec,
        "cadence_hz": cadence_hz,
        "crest_factor": crest,
        "cadence_jitter": jitter,
    }


def analyze_spectrum(
    spectrum_db: Sequence[float],
    sample_rate: int = 24000,
    cadence_hz: float = 0.0,
    crest_factor: float = 1.8,
    cadence_jitter: float = 0.1,
    rpm: Optional[int] = None,
) -> Dict[str, Any]:
    """Classify a spectrum + envelope profile across all 6 fault signatures + healthy idle."""
    if not spectrum_db:
        raise ValueError("No audio spectrum provided.")
    floor_db = sorted(spectrum_db)[len(spectrum_db) // 3]

    low_m, low_p, low_hz, low_flat = _band_stats(spectrum_db, sample_rate, 40, 180)
    knock_m, knock_p, knock_hz, knock_flat = _band_stats(spectrum_db, sample_rate, 80, 450)
    hum_m, hum_p, hum_hz, hum_flat = _band_stats(spectrum_db, sample_rate, 120, 380)
    grind_m, grind_p, grind_hz, grind_flat = _band_stats(spectrum_db, sample_rate, 1200, 4200)
    squeal_m, squeal_p, squeal_hz, squeal_flat = _band_stats(spectrum_db, sample_rate, 2200, 5800)
    hiss_m, hiss_p, hiss_hz, hiss_flat = _band_stats(spectrum_db, sample_rate, 4500, 11000)

    # Overall dominant frequency
    overall_peak = max(spectrum_db[1:]) if len(spectrum_db) > 1 else spectrum_db[0]
    overall_idx = list(spectrum_db).index(overall_peak)
    dominant_hz = round(overall_idx / float(len(spectrum_db)) * (sample_rate / 2.0), 1)

    scores: Dict[str, float] = {}

    # 1. Rod knock: strong 80-450 Hz + sharp impulse crest + periodic cadence (6-35 Hz) + low jitter
    rk = 0.0
    if knock_p - floor_db > 14:
        rk += min(40.0, (knock_p - floor_db - 10) * 1.4)
    if crest_factor >= 3.2:
        rk += min(35.0, (crest_factor - 2.6) * 14.0)
    if 5.5 <= cadence_hz <= 40.0 and cadence_jitter < 0.35:
        rk += 25.0
    scores["rod_knock"] = min(98.0, round(rk, 1))

    # 2. Belt squeal: high narrowband peak in 2200-5800 Hz (high peak above band mean, low flatness)
    bs = 0.0
    tonality = squeal_p - squeal_m
    if squeal_p - floor_db > 18 and tonality > 7.0:
        bs += min(55.0, (squeal_p - floor_db - 12) * 1.5)
        bs += min(35.0, tonality * 2.2)
    if squeal_flat < 0.55 and squeal_p - floor_db > 18:
        bs += 10.0
    scores["belt_squeal"] = min(98.0, round(bs, 1))

    # 3. Bearing hum: strong 120-380 Hz steady drone (low crest < 2.6, low cadence, not broad grind/hiss)
    bh = 0.0
    if hum_p - floor_db > 25:
        bh += min(45.0, (hum_p - floor_db - 12) * 1.6)
        if crest_factor < 2.6 and cadence_hz < 4.5:
            bh += 32.0
        if (hum_p - hiss_m) > 15 and (hum_p - grind_m) > 10:
            bh += 18.0
    scores["bearing_hum"] = min(98.0, round(bh, 1))

    # 4. Misfire cadence: strong 40-180 Hz + irregular cadence (high jitter >= 0.35, cadence 4-16 Hz)
    mc = 0.0
    if low_p - floor_db > 12:
        mc += min(36.0, (low_p - floor_db - 8) * 1.4)
    if 3.5 <= cadence_hz <= 18.0:
        mc += 24.0
    if cadence_jitter >= 0.32:
        mc += min(36.0, cadence_jitter * 60.0)
    scores["misfire_cadence"] = min(98.0, round(mc, 1))

    # 5. Vacuum hiss: elevated flat broadband energy 4500-11000 Hz
    vh = 0.0
    if hiss_m - floor_db > 12:
        vh += min(55.0, (hiss_m - floor_db - 8) * 2.2)
    if hiss_flat >= 0.65 and hiss_m - floor_db > 10:
        vh += 35.0
    if (hiss_p - hiss_m) < 9.0 and hiss_m - floor_db > 10:
        vh += 8.0
    scores["vacuum_hiss"] = min(98.0, round(vh, 1))

    # 6. Brake grind: broad harsh metallic scrape 1200-4200 Hz (elevated mean & high flatness vs narrow belt squeal)
    bg = 0.0
    if grind_m - floor_db > 14:
        bg += min(52.0, (grind_m - floor_db - 10) * 2.0)
    if grind_flat >= 0.58 and (grind_p - grind_m) < 12.0 and grind_m - floor_db > 12:
        bg += 34.0
    if crest_factor >= 2.6 and grind_m - floor_db > 12:
        bg += 12.0
    scores["brake_grind"] = min(98.0, round(bg, 1))

    max_fault = max(scores.values()) if scores else 0.0
    scores["healthy_idle"] = round(max(5.0, min(95.0, 92.0 - max_fault)), 1)

    ranked = sorted(
        (
            {
                "id": sid,
                "name": SIG_MAP[sid]["name"],
                "confidence": sc,
                "urgency": SIG_MAP[sid]["urgency"],
                "band_hz": SIG_MAP[sid]["band_hz"],
                "part_hint": SIG_MAP[sid]["part_hint"],
                "summary": SIG_MAP[sid]["summary"],
                "check_first": SIG_MAP[sid]["check_first"],
            }
            for sid, sc in scores.items()
        ),
        key=lambda r: r["confidence"],
        reverse=True,
    )
    top = ranked[0]

    return {
        "top": top,
        "matches": ranked,
        "dominant_hz": dominant_hz,
        "cadence_hz": round(float(cadence_hz), 1),
        "crest_factor": round(float(crest_factor), 2),
        "cadence_jitter": round(float(cadence_jitter), 2),
        "rpm": rpm,
        "bands": {
            "low_40_180": {"mean_db": low_m, "peak_db": low_p, "peak_hz": low_hz},
            "knock_hum_80_450": {"mean_db": knock_m, "peak_db": knock_p, "peak_hz": knock_hz},
            "grind_1200_4200": {"mean_db": grind_m, "peak_db": grind_p, "peak_hz": grind_hz},
            "squeal_2200_5800": {"mean_db": squeal_m, "peak_db": squeal_p, "peak_hz": squeal_hz},
            "hiss_4500_11000": {"mean_db": hiss_m, "peak_db": hiss_p, "peak_hz": hiss_hz},
        },
        "disclaimer": DISCLAIMER,
        "local_only": True,
    }


def analyze_request(body: Dict[str, Any]) -> Dict[str, Any]:
    """Handle /api/audio/analyze payload: simulated profile, raw PCM/WAV, or browser WebAudio FFT."""
    rpm = body.get("rpm")
    try:
        rpm_int = int(rpm) if rpm not in (None, "") else None
    except (TypeError, ValueError):
        rpm_int = None

    if body.get("profile"):
        pid = str(body["profile"])
        if pid not in SIG_MAP:
            raise ValueError("Unknown acoustic profile: %s" % pid)
        sim = generate_profile_spectrum(pid, rpm=rpm_int or 750)
        res = analyze_spectrum(
            sim["spectrum_db"],
            sample_rate=sim["sample_rate"],
            cadence_hz=sim["cadence_hz"],
            crest_factor=sim["crest_factor"],
            cadence_jitter=sim["cadence_jitter"],
            rpm=sim["rpm"],
        )
        res["simulated"] = True
        res["spectrum_db"] = sim["spectrum_db"]
        return res

    if body.get("wav_base64"):
        samples, sr = decode_wav_base64(str(body["wav_base64"]))
        spec, cad, crest, jitter = pcm_to_spectrum(samples, sample_rate=sr)
        res = analyze_spectrum(spec, sample_rate=sr, cadence_hz=cad, crest_factor=crest, cadence_jitter=jitter, rpm=rpm_int)
        res["simulated"] = False
        return res

    if body.get("pcm_samples"):
        samples = [float(x) for x in body["pcm_samples"][:96000]]
        sr = int(body.get("sample_rate") or 24000)
        spec, cad, crest, jitter = pcm_to_spectrum(samples, sample_rate=sr)
        res = analyze_spectrum(spec, sample_rate=sr, cadence_hz=cad, crest_factor=crest, cadence_jitter=jitter, rpm=rpm_int)
        res["simulated"] = False
        return res

    if body.get("spectrum_db"):
        spec = [float(x) for x in body["spectrum_db"][:2048]]
        sr = int(body.get("sample_rate") or 24000)
        cad = float(body.get("cadence_hz") or 0.0)
        crest = float(body.get("crest_factor") or 1.8)
        jitter = float(body.get("cadence_jitter") or 0.1)
        res = analyze_spectrum(spec, sample_rate=sr, cadence_hz=cad, crest_factor=crest, cadence_jitter=jitter, rpm=rpm_int)
        res["simulated"] = False
        return res

    raise ValueError("Send spectrum_db, pcm_samples, wav_base64, or a demo profile name.")
