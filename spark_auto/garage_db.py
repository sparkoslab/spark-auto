"""On-device SQLite garage database: multi-vehicle profiles, maintenance records, receipt vault, and 1-click export.

Pure Python standard library only (sqlite3). Syncs cleanly with legacy per-vehicle log.json files.
"""
from __future__ import annotations

import base64
import datetime
import hashlib
import html
import json
import re
import secrets
import sqlite3
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import assistant, maintenance

LOG_TYPES = ("scan", "repair", "maintenance", "event")
ALLOWED_RECEIPT_MIME = {
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "application/pdf": ".pdf",
}
MAX_RECEIPT_BYTES = 4_500_000


def _slug(s: str) -> str:
    out = re.sub(r"[^a-z0-9]+", "-", str(s or "").lower()).strip("-")
    return out[:48] or ("vehicle-" + secrets.token_hex(3))


class GarageDB:
    """Thread-safe local SQLite store for vehicles, service records, and receipts."""

    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.data_dir / "garage.db"
        self.lock = threading.RLock()
        self._init_db()

    def _conn(self) -> sqlite3.Connection:
        c = sqlite3.connect(str(self.db_path), timeout=15)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys = ON")
        return c

    def _init_db(self) -> None:
        with self.lock, self._conn() as c:
            c.executescript(
                """
                CREATE TABLE IF NOT EXISTS vehicles (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    year INTEGER,
                    make TEXT DEFAULT '',
                    model TEXT DEFAULT '',
                    trim TEXT DEFAULT '',
                    engine TEXT DEFAULT '',
                    vin TEXT DEFAULT '',
                    plate TEXT DEFAULT '',
                    mileage INTEGER DEFAULT 0,
                    mileage_source TEXT DEFAULT 'manual',
                    mileage_updated TEXT DEFAULT '',
                    oil_spec_json TEXT NOT NULL,
                    folder_id TEXT DEFAULT '',
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS service_log (
                    id TEXT PRIMARY KEY,
                    vehicle_id TEXT NOT NULL,
                    date TEXT NOT NULL,
                    miles INTEGER,
                    type TEXT NOT NULL,
                    category TEXT DEFAULT 'general',
                    title TEXT NOT NULL,
                    shop TEXT DEFAULT '',
                    cost_usd REAL,
                    notes TEXT DEFAULT '',
                    codes_json TEXT DEFAULT '[]',
                    added TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_log_vehicle ON service_log(vehicle_id, date DESC);
                CREATE TABLE IF NOT EXISTS receipts (
                    id TEXT PRIMARY KEY,
                    entry_id TEXT NOT NULL,
                    vehicle_id TEXT NOT NULL,
                    filename TEXT NOT NULL,
                    mime_type TEXT NOT NULL,
                    rel_path TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    sha256 TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_receipts_entry ON receipts(entry_id);
                CREATE INDEX IF NOT EXISTS idx_receipts_vehicle ON receipts(vehicle_id);
                """
            )

    def ensure_vehicle(
        self,
        vid: str,
        name: str,
        folder_id: str = "",
        year: Optional[int] = None,
        make: str = "",
        model: str = "",
        trim: str = "",
        engine: str = "",
        vin: str = "",
        plate: str = "",
        mileage: int = 0,
        oil_spec: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Ensure a folder-backed vehicle exists in SQLite without clobbering user edits."""
        with self.lock, self._conn() as c:
            row = c.execute("SELECT * FROM vehicles WHERE id = ?", (vid,)).fetchone()
            if row:
                return self._row_to_vehicle(row)
            now = datetime.datetime.now().isoformat(timespec="seconds")
            spec = maintenance.normalize_oil_spec(oil_spec)
            c.execute(
                """INSERT INTO vehicles
                   (id, name, year, make, model, trim, engine, vin, plate, mileage, mileage_source, mileage_updated, oil_spec_json, folder_id, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'manual', ?, ?, ?, ?)""",
                (
                    vid,
                    name,
                    year,
                    make,
                    model,
                    trim,
                    engine,
                    vin,
                    plate,
                    int(mileage or 0),
                    now[:10],
                    json.dumps(spec),
                    folder_id or vid,
                    now,
                ),
            )
            return self.get_vehicle(vid)  # type: ignore[return-value]

    def _row_to_vehicle(self, row: sqlite3.Row) -> Dict[str, Any]:
        try:
            spec = maintenance.normalize_oil_spec(json.loads(row["oil_spec_json"] or "{}"))
        except ValueError:
            spec = maintenance.default_oil_spec()
        return {
            "id": row["id"],
            "name": row["name"],
            "year": row["year"],
            "make": row["make"] or "",
            "model": row["model"] or "",
            "trim": row["trim"] or "",
            "engine": row["engine"] or "",
            "vin": row["vin"] or "",
            "plate": row["plate"] or "",
            "mileage": int(row["mileage"] or 0),
            "mileage_source": row["mileage_source"] or "manual",
            "mileage_updated": row["mileage_updated"] or "",
            "oil_spec": spec,
            "folder_id": row["folder_id"] or "",
            "created_at": row["created_at"] or "",
        }

    def get_vehicle(self, vid: str) -> Optional[Dict[str, Any]]:
        with self.lock, self._conn() as c:
            row = c.execute("SELECT * FROM vehicles WHERE id = ?", (vid,)).fetchone()
            return self._row_to_vehicle(row) if row else None

    def list_vehicles(self) -> List[Dict[str, Any]]:
        with self.lock, self._conn() as c:
            rows = c.execute("SELECT * FROM vehicles ORDER BY created_at ASC, id ASC").fetchall()
            return [self._row_to_vehicle(r) for r in rows]

    def upsert_vehicle(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """Add or update a vehicle profile."""
        year_raw = str(data.get("year") or "").strip()
        year: Optional[int] = None
        if year_raw:
            if not re.fullmatch(r"(19|20)\d{2}", year_raw):
                raise ValueError("Year should be 4 digits, like 2021.")
            year = int(year_raw)
        make = str(data.get("make") or "").strip()[:60]
        model = str(data.get("model") or "").strip()[:60]
        trim = str(data.get("trim") or "").strip()[:60]
        engine = str(data.get("engine") or "").strip()[:60]
        vin = re.sub(r"[^A-Za-z0-9]", "", str(data.get("vin") or "").upper())[:17]
        plate = str(data.get("plate") or "").strip().upper()[:16]

        name = str(data.get("name") or "").strip()[:100]
        if not name:
            parts = [str(year) if year else "", make, model, trim]
            name = " ".join(p for p in parts if p).strip()
        if not name:
            raise ValueError("Enter a vehicle name, or year, make and model.")

        mileage_raw = str(data.get("mileage") if data.get("mileage") is not None else "").replace(",", "").strip()
        mileage = 0
        if mileage_raw:
            if not re.fullmatch(r"\d{1,7}", mileage_raw):
                raise ValueError("Mileage should be a whole number, like 82450.")
            mileage = int(mileage_raw)

        vid = str(data.get("id") or "").strip()
        if not vid:
            base = _slug(name)
            vid = base
            n = 2
            while self.get_vehicle(vid) is not None:
                vid = f"{base}-{n}"
                n += 1

        existing = self.get_vehicle(vid)
        oil_spec = maintenance.normalize_oil_spec(data.get("oil_spec") or (existing["oil_spec"] if existing else None))
        folder_id = str(data.get("folder_id") or (existing["folder_id"] if existing else "") or "").strip()
        now = datetime.datetime.now().isoformat(timespec="seconds")
        msrc = str(data.get("mileage_source") or (existing["mileage_source"] if existing else "manual"))

        with self.lock, self._conn() as c:
            if existing:
                c.execute(
                    """UPDATE vehicles SET name=?, year=?, make=?, model=?, trim=?, engine=?, vin=?, plate=?,
                       mileage=?, mileage_source=?, mileage_updated=?, oil_spec_json=?, folder_id=? WHERE id=?""",
                    (name, year, make, model, trim, engine, vin, plate, mileage, msrc, now[:10], json.dumps(oil_spec), folder_id, vid),
                )
            else:
                c.execute(
                    """INSERT INTO vehicles
                       (id, name, year, make, model, trim, engine, vin, plate, mileage, mileage_source, mileage_updated, oil_spec_json, folder_id, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (vid, name, year, make, model, trim, engine, vin, plate, mileage, msrc, now[:10], json.dumps(oil_spec), folder_id, now),
                )
        return self.get_vehicle(vid)  # type: ignore[return-value]

    def update_mileage(self, vid: str, mileage: Any, source: str = "manual") -> Dict[str, Any]:
        s = str(mileage if mileage is not None else "").replace(",", "").strip()
        if not re.fullmatch(r"\d{1,7}", s):
            raise ValueError("Mileage should be a whole number, like 82500.")
        val = int(s)
        today = datetime.date.today().isoformat()
        with self.lock, self._conn() as c:
            row = c.execute("SELECT id FROM vehicles WHERE id = ?", (vid,)).fetchone()
            if not row:
                raise ValueError("Vehicle not found.")
            c.execute(
                "UPDATE vehicles SET mileage=?, mileage_source=?, mileage_updated=? WHERE id=?",
                (val, source, today, vid),
            )
        return self.get_vehicle(vid)  # type: ignore[return-value]

    def update_oil_spec(self, vid: str, oil_spec: Dict[str, Any]) -> Dict[str, Any]:
        spec = maintenance.normalize_oil_spec(oil_spec)
        with self.lock, self._conn() as c:
            row = c.execute("SELECT id FROM vehicles WHERE id = ?", (vid,)).fetchone()
            if not row:
                raise ValueError("Vehicle not found.")
            c.execute("UPDATE vehicles SET oil_spec_json=? WHERE id=?", (json.dumps(spec), vid))
        return self.get_vehicle(vid)  # type: ignore[return-value]

    # ---------- service log & receipts ----------
    def import_legacy_log(self, vid: str, legacy_path: Path) -> None:
        """One-way import of any entries present in legacy log.json not yet in SQLite."""
        if not legacy_path.is_file():
            return
        try:
            doc = json.loads(legacy_path.read_text(encoding="utf-8"))
            entries = doc.get("entries") or []
        except (OSError, ValueError):
            return
        with self.lock, self._conn() as c:
            for e in entries:
                eid = str(e.get("id") or secrets.token_hex(6))
                if c.execute("SELECT 1 FROM service_log WHERE id = ?", (eid,)).fetchone():
                    continue
                c.execute(
                    """INSERT INTO service_log (id, vehicle_id, date, miles, type, category, title, shop, cost_usd, notes, codes_json, added)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        eid,
                        vid,
                        str(e.get("date") or datetime.date.today().isoformat()),
                        e.get("miles"),
                        str(e.get("type") or "repair"),
                        str(e.get("category") or "general"),
                        str(e.get("title") or "Entry"),
                        str(e.get("shop") or ""),
                        e.get("cost_usd"),
                        str(e.get("notes") or ""),
                        json.dumps(e.get("codes") or []),
                        str(e.get("added") or datetime.datetime.now().isoformat(timespec="seconds")),
                    ),
                )

    def list_entries(self, vid: Optional[str] = None, kind: str = "", query: str = "") -> List[Dict[str, Any]]:
        """List service entries (for one vehicle or all vehicles) with attached receipts."""
        with self.lock, self._conn() as c:
            sql = "SELECT * FROM service_log WHERE 1=1"
            args: List[Any] = []
            if vid and vid != "all":
                sql += " AND vehicle_id = ?"
                args.append(vid)
            if kind and kind != "all":
                sql += " AND type = ?"
                args.append(kind)
            sql += " ORDER BY date DESC, added DESC"
            rows = c.execute(sql, args).fetchall()

            rec_rows = c.execute("SELECT * FROM receipts ORDER BY created_at DESC").fetchall()
            rec_by_entry: Dict[str, List[Dict[str, Any]]] = {}
            for r in rec_rows:
                rec_by_entry.setdefault(r["entry_id"], []).append(
                    {
                        "id": r["id"],
                        "entry_id": r["entry_id"],
                        "vehicle_id": r["vehicle_id"],
                        "filename": r["filename"],
                        "mime_type": r["mime_type"],
                        "size_bytes": r["size_bytes"],
                        "sha256": r["sha256"],
                        "created_at": r["created_at"],
                        "url": f"/api/receipts/{r['id']}",
                    }
                )

            vnames = {r["id"]: r["name"] for r in c.execute("SELECT id, name FROM vehicles").fetchall()}

        q = query.strip().lower()
        out: List[Dict[str, Any]] = []
        for r in rows:
            codes = json.loads(r["codes_json"] or "[]")
            entry = {
                "id": r["id"],
                "vehicle_id": r["vehicle_id"],
                "vehicle_name": vnames.get(r["vehicle_id"], r["vehicle_id"]),
                "date": r["date"],
                "miles": r["miles"],
                "type": r["type"],
                "category": r["category"] or "general",
                "title": r["title"],
                "shop": r["shop"] or "",
                "cost_usd": r["cost_usd"],
                "notes": r["notes"] or "",
                "codes": codes,
                "added": r["added"],
                "receipts": rec_by_entry.get(r["id"], []),
            }
            if q:
                hay = " ".join([entry["title"], entry["notes"], entry["shop"], entry["vehicle_name"], " ".join(codes)]).lower()
                if q not in hay:
                    continue
            out.append(entry)
        return out

    def add_entry(self, vid: str, body: Dict[str, Any]) -> Dict[str, Any]:
        """Validate and add a service log entry (with optional base64 receipt attachment)."""
        try:
            date = datetime.date.fromisoformat(str(body.get("date", "")))
        except ValueError:
            raise ValueError("Pick a date.")
        if date > datetime.date.today() + datetime.timedelta(days=1):
            raise ValueError("That date hasn't happened yet.")
        if body.get("type") not in LOG_TYPES:
            raise ValueError("Pick what kind of entry this is.")
        typed = str(body.get("codes") or "")
        title = str(body.get("title") or "").strip()
        notes = str(body.get("notes") or "").strip()
        codes = assistant.codes_in(typed)
        if typed.strip() and not codes:
            notes = (notes + "\nCode as typed: " + typed.strip()).strip()
        title = title or ("Scan: " + (", ".join(codes) or "no codes") if body["type"] == "scan" else "")
        if not title:
            raise ValueError("Say what you did, in a few words.")
        miles_str = str(body.get("miles") if body.get("miles") is not None else "").replace(",", "").strip()
        if miles_str and not re.fullmatch(r"\d{1,7}", miles_str):
            raise ValueError("Miles should be just a number, like 63500.")
        miles_int = int(miles_str) if miles_str else None

        cost_raw = str(body.get("cost_usd") if body.get("cost_usd") is not None else "").replace("$", "").replace(",", "").strip()
        cost_val: Optional[float] = None
        if cost_raw:
            try:
                cost_val = round(float(cost_raw), 2)
                if cost_val < 0 or cost_val > 1_000_000:
                    raise ValueError
            except ValueError:
                raise ValueError("Cost should be a dollar amount, like 64.50.")

        shop = str(body.get("shop") or "").strip()[:80]
        category = str(body.get("category") or "general").strip()[:40]
        eid = secrets.token_hex(6)
        added = datetime.datetime.now().isoformat(timespec="seconds")

        with self.lock, self._conn() as c:
            c.execute(
                """INSERT INTO service_log (id, vehicle_id, date, miles, type, category, title, shop, cost_usd, notes, codes_json, added)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (eid, vid, date.isoformat(), miles_int, body["type"], category, title, shop, cost_val, notes, json.dumps(codes), added),
            )
            if miles_int is not None:
                vrow = c.execute("SELECT mileage FROM vehicles WHERE id = ?", (vid,)).fetchone()
                if vrow and miles_int > int(vrow["mileage"] or 0):
                    c.execute(
                        "UPDATE vehicles SET mileage=?, mileage_source='log', mileage_updated=? WHERE id=?",
                        (miles_int, date.isoformat(), vid),
                    )

        receipt_meta = None
        if isinstance(body.get("receipt"), dict) and body["receipt"].get("data_base64"):
            receipt_meta = self.add_receipt(vid, eid, body["receipt"])

        return {
            "id": eid,
            "vehicle_id": vid,
            "date": date.isoformat(),
            "miles": miles_int,
            "type": body["type"],
            "category": category,
            "title": title,
            "shop": shop,
            "cost_usd": cost_val,
            "notes": notes,
            "codes": codes,
            "added": added,
            "receipts": [receipt_meta] if receipt_meta else [],
        }

    def add_receipt(self, vid: str, entry_id: str, rec: Dict[str, Any]) -> Dict[str, Any]:
        mime = str(rec.get("mime_type") or "").lower().split(";")[0].strip()
        if mime not in ALLOWED_RECEIPT_MIME:
            raise ValueError("Receipt must be a JPG, PNG, WebP photo or PDF file.")
        b64 = str(rec.get("data_base64") or "")
        if "," in b64 and b64.startswith("data:"):
            b64 = b64.split(",", 1)[1]
        try:
            raw = base64.b64decode(b64, validate=True)
        except ValueError:
            raise ValueError("Could not decode receipt attachment.")
        if not raw:
            raise ValueError("Receipt file is empty.")
        if len(raw) > MAX_RECEIPT_BYTES:
            raise ValueError("Receipt file is too large (max 4.5 MB).")

        rid = secrets.token_hex(8)
        ext = ALLOWED_RECEIPT_MIME[mime]
        orig_name = re.sub(r"[^A-Za-z0-9._\- ]+", "_", str(rec.get("filename") or f"receipt{ext}")).strip()[:100] or f"receipt{ext}"
        rel_dir = Path(_slug(vid)) / "receipts"
        full_dir = self.data_dir / rel_dir
        full_dir.mkdir(parents=True, exist_ok=True)
        rel_path = str(rel_dir / f"{rid}{ext}")
        (self.data_dir / rel_path).write_bytes(raw)
        digest = hashlib.sha256(raw).hexdigest()
        now = datetime.datetime.now().isoformat(timespec="seconds")

        with self.lock, self._conn() as c:
            c.execute(
                """INSERT INTO receipts (id, entry_id, vehicle_id, filename, mime_type, rel_path, size_bytes, sha256, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (rid, entry_id, vid, orig_name, mime, rel_path, len(raw), digest, now),
            )
        return {
            "id": rid,
            "entry_id": entry_id,
            "vehicle_id": vid,
            "filename": orig_name,
            "mime_type": mime,
            "size_bytes": len(raw),
            "sha256": digest,
            "created_at": now,
            "url": f"/api/receipts/{rid}",
        }

    def get_receipt_file(self, rid: str) -> Optional[Tuple[bytes, str, str]]:
        with self.lock, self._conn() as c:
            row = c.execute("SELECT filename, mime_type, rel_path FROM receipts WHERE id = ?", (rid,)).fetchone()
        if not row:
            return None
        path = (self.data_dir / row["rel_path"]).resolve()
        if self.data_dir.resolve() not in path.parents or not path.is_file():
            return None
        return path.read_bytes(), row["mime_type"], row["filename"]

    def receipt_count(self, vid: str) -> int:
        with self.lock, self._conn() as c:
            row = c.execute("SELECT COUNT(*) AS n FROM receipts WHERE vehicle_id = ?", (vid,)).fetchone()
            return int(row["n"]) if row else 0

    def export_history(self, vid: Optional[str] = None, fmt: str = "json") -> Tuple[bytes, str, str]:
        """Generate a 1-click exportable resale/warranty service history (JSON or printable HTML)."""
        vehicles_list = [self.get_vehicle(vid)] if (vid and vid != "all" and self.get_vehicle(vid)) else self.list_vehicles()
        vehicles_clean = [v for v in vehicles_list if v]
        entries = self.list_entries(vid if (vid and vid != "all") else None)
        total_cost = round(sum(float(e["cost_usd"]) for e in entries if e.get("cost_usd") is not None), 2)
        generated = datetime.datetime.now().isoformat(timespec="seconds")

        payload = {
            "exported_by": "Spark Auto (Spark OS Lab — 100% Local Vault)",
            "generated_at": generated,
            "vehicles": vehicles_clean,
            "entry_count": len(entries),
            "total_cost_usd": total_cost,
            "entries": entries,
        }
        stem = f"spark-auto-history-{_slug(vid or 'all-vehicles')}-{generated[:10]}"
        if fmt == "html":
            v_cards = []
            for v in vehicles_clean:
                meta = " · ".join(x for x in [str(v["year"] or ""), v["make"], v["model"], v["trim"], v["engine"]] if x)
                v_cards.append(
                    "<div class='v'><h2>%s</h2><p>%s</p>"
                    "<p>VIN: <b>%s</b> · Plate: <b>%s</b> · Odometer: <b>%s mi</b> · Oil Spec: <b>%s</b></p></div>"
                    % (
                        html.escape(v["name"]),
                        html.escape(meta),
                        html.escape(v["vin"] or "—"),
                        html.escape(v["plate"] or "—"),
                        f"{v['mileage']:,}",
                        html.escape(v["oil_spec"]["label"]),
                    )
                )
            rows_html = []
            for e in entries:
                mi_txt = f"{e['miles']:,} mi" if e["miles"] is not None else "—"
                cost_txt = f"${e['cost_usd']:,.2f}" if e["cost_usd"] is not None else "—"
                note_html = f"<br><small>{html.escape(e['notes'])}</small>" if e["notes"] else ""
                rows_html.append(
                    "<tr><td>%s</td><td>%s</td><td>%s</td><td><b>%s</b>%s</td><td>%s</td><td>%s</td><td>%d file(s)</td></tr>"
                    % (
                        html.escape(e["date"]),
                        html.escape(e["vehicle_name"]),
                        mi_txt,
                        html.escape(e["title"]),
                        note_html,
                        html.escape(e["shop"] or "DIY"),
                        cost_txt,
                        len(e["receipts"]),
                    )
                )
            doc = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Service History Report · Spark Auto</title>
<style>
body{font-family:-apple-system,BlinkMacSystemFont,Segoe UI,sans-serif;max-width:960px;margin:28px auto;padding:0 18px;color:#111;line-height:1.45}
h1{margin:0 0 4px} .meta{color:#555;font-size:13px;margin-bottom:20px}
.v{border:1px solid #d5dbe3;border-radius:10px;padding:12px 16px;margin-bottom:14px;background:#f8fafc}
.v h2{margin:0 0 4px;font-size:18px} .v p{margin:2px 0;font-size:14px}
table{width:100%%;border-collapse:collapse;font-size:14px;margin-top:12px}
th,td{border-bottom:1px solid #e2e8f0;padding:8px 10px;text-align:left;vertical-align:top}
th{background:#f1f5f9;font-weight:600}
.sum{margin-top:14px;font-weight:600}
@media print{body{margin:0}}
</style></head><body>
<h1>Vehicle Service History &amp; Receipt Log</h1>
<p class="meta">Exported locally by Spark Auto (Spark OS Lab) on %s · %d record(s) · Total logged spend: $%s</p>
%s
<table><thead><tr><th>Date</th><th>Vehicle</th><th>Mileage</th><th>Service / Notes</th><th>Shop / DIY</th><th>Cost</th><th>Receipts</th></tr></thead>
<tbody>%s</tbody></table>
<p class="sum">100%% local record — suitable for resale or warranty documentation.</p>
</body></html>""" % (
                html.escape(generated),
                len(entries),
                f"{total_cost:,.2f}",
                "".join(v_cards),
                "".join(rows_html) or '<tr><td colspan="7">No service records logged yet.</td></tr>',
            )
            return doc.encode("utf-8"), "text/html; charset=utf-8", f"{stem}.html"
        return json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8", f"{stem}.json"
