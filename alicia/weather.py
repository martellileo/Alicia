"""
Serviços autônomos de Clima, Previsão do Tempo e Geolocalização.

Independente do Noctalia e 100% multiplataforma (Linux / Windows / macOS):
- Detecção automática de localidade (IP / Geocoding).
- API Open-Meteo (gratuita, sem token, global).
- Cache local para economizar requisições e funcionar offline.
"""

from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import time
from typing import Any
import urllib.parse
import urllib.request


WMO_CODES_PT: dict[int, str] = {
    0: "céu limpo",
    1: "predominantemente limpo",
    2: "parcialmente nublado",
    3: "encoberto",
    45: "neblina",
    48: "nevoeiro com geada",
    51: "garoa leve",
    53: "garoa moderada",
    55: "garoa intensa",
    61: "chuva fraca",
    63: "chuva moderada",
    65: "chuva forte",
    71: "neve fraca",
    80: "pancadas de chuva leves",
    81: "pancadas de chuva moderadas",
    82: "pancadas de chuva fortes",
    95: "tempestade com trovoadas",
    96: "tempestade com granizo leve",
    99: "tempestade com granizo forte",
}

CACHE_FILE = Path(__file__).resolve().parent.parent / "data" / "weather_cache.json"


class WeatherService:
    """Provedor autônomo de clima e geolocalização."""

    DEFAULT_CITY = "Presidente Epitácio"
    DEFAULT_LAT = -21.7633
    DEFAULT_LON = -52.1156

    @classmethod
    def get_location_by_ip(cls) -> tuple[str, float, float]:
        """Tenta descobrir a localização aproximada via IP público ou retorna padrão."""
        try:
            req = urllib.request.Request("http://ip-api.com/json/?fields=city,lat,lon,status", headers={"User-Agent": "Alicia/2.0"})
            with urllib.request.urlopen(req, timeout=3.5) as r:
                data = json.loads(r.read().decode("utf-8"))
            if data.get("status") == "success":
                city = data.get("city") or cls.DEFAULT_CITY
                return city, float(data["lat"]), float(data["lon"])
        except Exception:
            pass
        return cls.DEFAULT_CITY, cls.DEFAULT_LAT, cls.DEFAULT_LON

    @classmethod
    def geocode_city(cls, city_name: str) -> tuple[str, float, float] | None:
        """Busca coordenadas de uma cidade pelo nome via Open-Meteo Geocoding."""
        try:
            url = (
                "https://geocoding-api.open-meteo.com/v1/search?name="
                + urllib.parse.quote(city_name.strip())
                + "&count=1&language=pt&format=json"
            )
            req = urllib.request.Request(url, headers={"User-Agent": "Alicia/2.0"})
            with urllib.request.urlopen(req, timeout=4.5) as r:
                data = json.loads(r.read().decode("utf-8"))
            results = data.get("results") or []
            if results:
                top = results[0]
                name = top.get("name", city_name)
                admin1 = top.get("admin1", "")
                country = top.get("country", "")
                full_name = ", ".join(p for p in (name, admin1, country) if p)
                return full_name, float(top["latitude"]), float(top["longitude"])
        except Exception:
            pass
        return None

    @classmethod
    def fetch_weather(cls, city_query: str | None = None) -> str:
        """
        Retorna o clima atual e previsão de hoje/amanhã para a cidade solicitada
        (ou a padrão / cache).
        """
        now = time.time()
        city_name = None
        lat = cls.DEFAULT_LAT
        lon = cls.DEFAULT_LON

        if city_query and len(city_query.strip()) >= 3:
            geo = cls.geocode_city(city_query)
            if geo:
                city_name, lat, lon = geo
            else:
                city_name = city_query
        else:
            # Cidade padrão
            city_name = cls.DEFAULT_CITY

        # Verifica cache recente (< 15 minutos) para a mesma cidade
        if CACHE_FILE.exists() and not city_query:
            try:
                cached = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
                if now - cached.get("timestamp", 0) < 900:
                    return cached.get("summary", "")
            except Exception:
                pass

        try:
            url = (
                f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
                "&current=temperature_2m,apparent_temperature,relative_humidity_2m,wind_speed_10m,weather_code"
                "&daily=temperature_2m_max,temperature_2m_min,weather_code"
                "&forecast_days=2&timezone=auto"
            )
            req = urllib.request.Request(url, headers={"User-Agent": "Alicia/2.0"})
            with urllib.request.urlopen(req, timeout=6.0) as r:
                data = json.loads(r.read().decode("utf-8"))

            curr = data.get("current") or {}
            daily = data.get("daily") or {}
            code = int(curr.get("weather_code", 0))
            desc = WMO_CODES_PT.get(code, "tempo estável")
            temp = curr.get("temperature_2m")
            feels = curr.get("apparent_temperature")
            hum = curr.get("relative_humidity_2m")
            wind = curr.get("wind_speed_10m")

            lines = [
                f"Clima atual em {city_name}: {temp}°C (sensação de {feels}°C), {desc}, "
                f"umidade {hum}%, vento {wind} km/h."
            ]
            t_min = daily.get("temperature_2m_min") or []
            t_max = daily.get("temperature_2m_max") or []
            d_codes = daily.get("weather_code") or []
            if t_min and t_max:
                d0_desc = WMO_CODES_PT.get(int(d_codes[0]), "") if d_codes else ""
                lines.append(f"Hoje: mín {t_min[0]}°C / máx {t_max[0]}°C ({d0_desc}).")
            if len(t_min) > 1 and len(t_max) > 1:
                d1_desc = WMO_CODES_PT.get(int(d_codes[1]), "") if len(d_codes) > 1 else ""
                lines.append(f"Amanhã: mín {t_min[1]}°C / máx {t_max[1]}°C ({d1_desc}).")

            summary = "\n".join(lines)

            # Salva no cache se for a cidade principal
            if not city_query or "epitacio" in city_name.lower():
                try:
                    CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
                    CACHE_FILE.write_text(json.dumps({"timestamp": now, "summary": summary}, ensure_ascii=False), encoding="utf-8")
                except Exception:
                    pass

            return summary
        except Exception as exc:
            # Se a internet falhar e tiver cache velho, usa o cache
            if CACHE_FILE.exists():
                try:
                    cached = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
                    return cached.get("summary", "") + "\n(dados em cache local)"
                except Exception:
                    pass
            return f"Não foi possível obter os dados de clima no momento ({exc})."
