"""Every setting, read from environment variables. The defaults run the demo with no hardware and no model."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


@dataclass
class Settings:
    host: str = "127.0.0.1"
    port: int = 8321
    vehicle_dir: Path = ROOT / "data" / "vehicles" / "demo-pickup"
    docs_dir: Path = ROOT / "my_vehicle_docs"
    dtc_file: Path = ROOT / "data" / "dtc_generic.json"
    web_dir: Path = ROOT / "web"
    obd_mode: str = "mock"          # mock | serial | ble
    obd_port: str = ""              # serial: for example /dev/ttyUSB0, /dev/rfcomm0 or COM5
    obd_baud: int = 38400
    obd_address: str = ""           # ble: the adapter's Bluetooth address (or its ID on macOS)
    obd_write_uuid: str = ""
    obd_notify_uuid: str = ""
    llm_url: str = "http://127.0.0.1:8080/v1"
    llm_model: str = ""
    llm_api_key: str = ""
    llm_timeout: float = 120.0

    @classmethod
    def from_env(cls, env: dict | None = None) -> "Settings":
        env = os.environ if env is None else env
        s = cls()
        text = {"host": "SPARK_AUTO_HOST", "obd_mode": "SPARK_AUTO_OBD", "obd_port": "SPARK_AUTO_OBD_PORT",
                "obd_address": "SPARK_AUTO_OBD_ADDRESS", "obd_write_uuid": "SPARK_AUTO_OBD_WRITE_UUID",
                "obd_notify_uuid": "SPARK_AUTO_OBD_NOTIFY_UUID", "llm_url": "SPARK_AUTO_LLM_URL",
                "llm_model": "SPARK_AUTO_LLM_MODEL", "llm_api_key": "SPARK_AUTO_LLM_API_KEY"}
        for field, name in text.items():
            if env.get(name):
                setattr(s, field, env[name].strip())
        for field, name in {"vehicle_dir": "SPARK_AUTO_VEHICLE", "docs_dir": "SPARK_AUTO_DOCS"}.items():
            if env.get(name):
                setattr(s, field, Path(env[name]).expanduser().resolve())
        for field, name, kind in (("port", "SPARK_AUTO_PORT", int), ("obd_baud", "SPARK_AUTO_OBD_BAUD", int),
                                  ("llm_timeout", "SPARK_AUTO_LLM_TIMEOUT", float)):
            if env.get(name):
                setattr(s, field, kind(env[name]))
        s.obd_mode = s.obd_mode.lower()
        if s.obd_mode not in ("mock", "serial", "ble"):
            raise ValueError(f"SPARK_AUTO_OBD must be mock, serial or ble (got {s.obd_mode!r})")
        return s
