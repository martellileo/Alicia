"""
Leituras estruturadas do sistema (para os cards e a página "Meu PC") e
previsão do tempo estruturada (Open-Meteo) para a página "Clima".
"""

from __future__ import annotations

from datetime import datetime
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import time
from typing import Any
import urllib.request

try:
    import psutil  # type: ignore
except Exception:  # pragma: no cover
    psutil = None  # type: ignore

from alicia.weather import WMO_CODES_PT, WeatherService


def _run(args: list[str], timeout: float = 1.5) -> str:
    try:
        res = subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False)
        return (res.stdout or "").strip()
    except Exception:
        return ""


# ==============================================================================
# SISTEMA
# ==============================================================================

def system_snapshot() -> dict[str, Any]:
    snap: dict[str, Any] = {
        "host": platform.node(),
        "os": platform.system(),
        "cpu": 0.0,
        "cpu_temp": None,
        "ram_pct": 0.0,
        "ram_used_gb": 0.0,
        "ram_total_gb": 0.0,
        "disk_pct": 0.0,
        "disk_free_gb": 0.0,
        "battery": None,
        "charging": None,
        "uptime": "",
        "window": "",
        "workspace": "",
        "volume": None,
        "muted": False,
    }
    if psutil is not None:
        snap["cpu"] = psutil.cpu_percent(interval=None)
        vm = psutil.virtual_memory()
        snap["ram_pct"] = vm.percent
        snap["ram_used_gb"] = (vm.total - vm.available) / 1024**3
        snap["ram_total_gb"] = vm.total / 1024**3
        try:
            bat = psutil.sensors_battery()
            if bat is not None:
                snap["battery"] = round(bat.percent)
                snap["charging"] = bool(bat.power_plugged)
        except Exception:
            pass
        try:
            temps = psutil.sensors_temperatures()
            vals = [t.current for arr in temps.values() for t in arr if 10 < t.current < 120]
            if vals:
                snap["cpu_temp"] = max(vals)
        except Exception:
            pass
        up = time.time() - psutil.boot_time()
        h, rem = divmod(int(up), 3600)
        snap["uptime"] = f"{h}h {rem // 60:02d}min"

    try:
        du = shutil.disk_usage(Path.home())
        snap["disk_pct"] = du.used / du.total * 100.0
        snap["disk_free_gb"] = du.free / 1024**3
    except Exception:
        pass

    if os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
        try:
            win = json.loads(_run(["hyprctl", "activewindow", "-j"]) or "{}")
            snap["window"] = win.get("title") or win.get("class") or ""
            ws = json.loads(_run(["hyprctl", "activeworkspace", "-j"]) or "{}")
            snap["workspace"] = str(ws.get("name") or ws.get("id") or "")
        except Exception:
            pass

    raw = _run(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"])
    m = re.search(r"([0-9]+(?:\.[0-9]+)?)", raw)
    if m:
        snap["volume"] = int(round(float(m.group(1)) * 100))
        snap["muted"] = "MUTED" in raw
    return snap


def set_system_volume(pct: int) -> None:
    _run(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{max(0, min(100, pct))}%"])


def toggle_system_mute() -> None:
    _run(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "toggle"])


# ==============================================================================
# CLIMA ESTRUTURADO
# ==============================================================================

WEATHER_ICONS = {
    0: "\ue30d",   # sol
    1: "\ue30d",
    2: "\ue302",   # sol com nuvem
    3: "\ue312",   # nuvem
    45: "\ue313",  # névoa
    48: "\ue313",
    51: "\ue31b",  # chuva
    53: "\ue31b",
    55: "\ue31b",
    61: "\ue31b",
    63: "\ue318",  # chuva forte
    65: "\ue318",
    71: "\ue31a",  # neve
    80: "\ue31b",
    81: "\ue318",
    82: "\ue318",
    95: "\ue31d",  # tempestade
    96: "\ue31d",
    99: "\ue31d",
}

_WEATHER_CACHE: dict[str, Any] = {"ts": 0.0, "data": None}


def weather_icon(code: int, is_day: bool = True) -> str:
    if code in (0, 1) and not is_day:
        return "\ue32b"  # lua
    return WEATHER_ICONS.get(code, "\ue312")


def weather_snapshot(force: bool = False) -> dict[str, Any] | None:
    """Clima atual + próximas 12h + 7 dias (cache de 10 min)."""
    now = time.time()
    if not force and _WEATHER_CACHE["data"] and now - _WEATHER_CACHE["ts"] < 600:
        return _WEATHER_CACHE["data"]

    lat, lon, city = WeatherService.DEFAULT_LAT, WeatherService.DEFAULT_LON, WeatherService.DEFAULT_CITY
    url = (
        f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
        "&current=temperature_2m,apparent_temperature,relative_humidity_2m,wind_speed_10m,weather_code,is_day"
        "&hourly=temperature_2m,weather_code,precipitation_probability,is_day"
        "&daily=temperature_2m_max,temperature_2m_min,weather_code,precipitation_probability_max,sunrise,sunset"
        "&forecast_days=7&timezone=auto"
    )
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Alicia/2.0"})
        with urllib.request.urlopen(req, timeout=6.0) as r:
            data = json.loads(r.read().decode("utf-8"))
    except Exception:
        return _WEATHER_CACHE["data"]

    cur = data.get("current") or {}
    code = int(cur.get("weather_code", 0))
    out: dict[str, Any] = {
        "city": city,
        "temp": cur.get("temperature_2m"),
        "feels": cur.get("apparent_temperature"),
        "humidity": cur.get("relative_humidity_2m"),
        "wind": cur.get("wind_speed_10m"),
        "code": code,
        "desc": WMO_CODES_PT.get(code, "tempo estável"),
        "icon": weather_icon(code, bool(cur.get("is_day", 1))),
        "hourly": [],
        "daily": [],
    }

    hourly = data.get("hourly") or {}
    times = hourly.get("time") or []
    now_key = datetime.now().strftime("%Y-%m-%dT%H:00")
    start = next((i for i, t in enumerate(times) if t >= now_key), 0)
    for i in range(start, min(start + 12, len(times))):
        hc = int(hourly["weather_code"][i])
        out["hourly"].append(
            {
                "hour": times[i][11:16],
                "temp": hourly["temperature_2m"][i],
                "rain": (hourly.get("precipitation_probability") or [0] * len(times))[i],
                "icon": weather_icon(hc, bool(hourly.get("is_day", [1] * len(times))[i])),
            }
        )

    daily = data.get("daily") or {}
    week = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]
    for i, d in enumerate(daily.get("time") or []):
        dc = int(daily["weather_code"][i])
        dt = datetime.fromisoformat(d)
        out["daily"].append(
            {
                "label": "Hoje" if i == 0 else week[dt.weekday()].capitalize(),
                "min": daily["temperature_2m_min"][i],
                "max": daily["temperature_2m_max"][i],
                "rain": (daily.get("precipitation_probability_max") or [0] * 7)[i],
                "icon": weather_icon(dc),
                "desc": WMO_CODES_PT.get(dc, ""),
                "sunrise": (daily.get("sunrise") or [""] * 7)[i][11:16],
                "sunset": (daily.get("sunset") or [""] * 7)[i][11:16],
            }
        )

    _WEATHER_CACHE.update(ts=now, data=out)
    return out
