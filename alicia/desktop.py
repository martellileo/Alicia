"""
Integração Nativa da Alicia com o Desktop (Noctalia Shell + Hyprland + PipeWire + Google Calendar).

Permite que a Alicia:
1. Leia o clima em tempo real direto do cache do Noctalia (`~/.cache/noctalia/weather.json`,
   configurado para Presidente Epitácio) ou busque na API Open-Meteo/Noctalia para qualquer cidade.
2. Consulte os eventos e aulas reais do Google Calendar do Léo usando a credencial OAuth
   do próprio Noctalia no chaveiro do sistema (`libsecret`).
3. Leia métricas reais do notebook: CPU, temperatura (°C), RAM, bateria, volume, Wi-Fi,
   Bluetooth e janelas/workspaces do Hyprland.
4. Execute comandos diretos no desktop via `noctalia msg` (volume, mute, microfone, brilho,
   mídia, wallpaper, luz noturna, Não Perturbe, abrir calendário/configurações).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import subprocess
import time
from typing import Any
import unicodedata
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

_CALENDAR_CACHE: dict[str, Any] = {
    "access_token": None,
    "expires_at": 0.0,
    "events_summary": None,
    "events_fetched_at": 0.0,
}


def _strip_accents(text: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c) != "Mn"
    )


def _run_cmd(args: list[str], timeout: float = 2.5) -> str:
    try:
        res = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return (res.stdout or "").strip()
    except Exception:
        return ""


# ==============================================================================
# 1. CLIMA (NOCTALIA CACHE + OPEN-METEO FALLBACK)
# ==============================================================================

def _format_noctalia_weather_snapshot(snap: dict[str, Any]) -> str:
    loc = snap.get("location_name") or "Presidente Epitácio"
    curr = snap.get("current") or {}
    temp = curr.get("temperature_c")
    feels = curr.get("apparent_temperature_c")
    hum = curr.get("relative_humidity_percent")
    wind = curr.get("wind_speed_kmh")
    code = int(curr.get("weather_code", 0))
    desc = WMO_CODES_PT.get(code, "tempo estável")

    lines = [
        f"Clima atual em {loc} (via Noctalia): {temp}°C (sensação de {feels}°C), {desc}, "
        f"umidade {hum}%, vento {wind} km/h."
    ]
    days = snap.get("forecast_days") or []
    if days:
        d0 = days[0]
        d0_desc = WMO_CODES_PT.get(int(d0.get("weather_code", 0)), "")
        lines.append(
            f"Hoje ({d0.get('date_iso')}): mín {d0.get('temperature_min_c')}°C / "
            f"máx {d0.get('temperature_max_c')}°C ({d0_desc})."
        )
    if len(days) > 1:
        d1 = days[1]
        d1_desc = WMO_CODES_PT.get(int(d1.get("weather_code", 0)), "")
        lines.append(
            f"Amanhã ({d1.get('date_iso')}): mín {d1.get('temperature_min_c')}°C / "
            f"máx {d1.get('temperature_max_c')}°C ({d1_desc})."
        )
    return "\n".join(lines)


def _fetch_open_meteo_city(city_query: str) -> str | None:
    try:
        geo_url = (
            "https://geocoding-api.open-meteo.com/v1/search?name="
            + urllib.parse.quote(city_query)
            + "&count=1&language=pt&format=json"
        )
        req = urllib.request.Request(geo_url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=6.0) as r:
            geo = json.loads(r.read().decode("utf-8"))
        results = geo.get("results") or []
        if not results:
            return None
        top = results[0]
        lat = top["latitude"]
        lon = top["longitude"]
        name = top.get("name", city_query)
        admin1 = top.get("admin1", "")
        country = top.get("country", "")
        label = ", ".join(p for p in (name, admin1, country) if p)

        wx_url = (
            f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
            "&current=temperature_2m,apparent_temperature,relative_humidity_2m,wind_speed_10m,weather_code"
            "&daily=temperature_2m_max,temperature_2m_min,weather_code"
            "&forecast_days=2&timezone=auto"
        )
        wx_req = urllib.request.Request(wx_url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(wx_req, timeout=6.0) as r:
            wx = json.loads(r.read().decode("utf-8"))
        curr = wx.get("current") or {}
        daily = wx.get("daily") or {}
        code = int(curr.get("weather_code", 0))
        desc = WMO_CODES_PT.get(code, "tempo estável")

        out = [
            f"Clima atual em {label}: {curr.get('temperature_2m')}°C "
            f"(sensação de {curr.get('apparent_temperature')}°C), {desc}, "
            f"umidade {curr.get('relative_humidity_2m')}%, vento {curr.get('wind_speed_10m')} km/h."
        ]
        t_min = daily.get("temperature_2m_min") or []
        t_max = daily.get("temperature_2m_max") or []
        d_codes = daily.get("weather_code") or []
        if t_min and t_max:
            d0_desc = WMO_CODES_PT.get(int(d_codes[0]), "") if d_codes else ""
            out.append(f"Hoje: mín {t_min[0]}°C / máx {t_max[0]}°C ({d0_desc}).")
        if len(t_min) > 1 and len(t_max) > 1:
            d1_desc = WMO_CODES_PT.get(int(d_codes[1]), "") if len(d_codes) > 1 else ""
            out.append(f"Amanhã: mín {t_min[1]}°C / máx {t_max[1]}°C ({d1_desc}).")
        return "\n".join(out)
    except Exception:
        return None


from alicia.weather import WeatherService


def get_weather_info(user_text: str = "") -> str:
    """Retorna o clima atual e previsão (usando WeatherService autônomo, sem depender de cache do Noctalia)."""
    norm = _strip_accents(user_text.lower())
    m = re.search(
        r"\b(?:clima|tempo|temperatura|chuva|chover|previsao)\s+(?:em|de|no|na|para)\s+([a-z\s]{3,30})",
        norm,
    )
    city_cand = None
    if m:
        candidate = m.group(1).strip()
        for stop in ("hoje", "amanha", "agora", "por favor", "alicia"):
            candidate = re.sub(rf"\b{stop}\b.*$", "", candidate).strip()
        if candidate and candidate not in {"mim", "casa", "aqui"}:
            city_cand = candidate

    return WeatherService.fetch_weather(city_cand)


# ==============================================================================
# 2. GOOGLE CALENDAR (VIA CREDENCIAL OAUTH DO NOCTALIA)
# ==============================================================================

def _get_noctalia_google_token() -> str | None:
    now = time.time()
    if _CALENDAR_CACHE["access_token"] and now < float(_CALENDAR_CACHE["expires_at"]) - 30:
        return str(_CALENDAR_CACHE["access_token"])

    try:
        import gi
        gi.require_version("Secret", "1")
        from gi.repository import Secret

        service = Secret.Service.get_sync(Secret.ServiceFlags.LOAD_COLLECTIONS, None)
        refresh_token = None
        for coll in service.get_collections():
            for item in coll.get_items():
                attrs = item.get_attributes()
                if (
                    attrs.get("application") == "noctalia"
                    and attrs.get("name") == "refresh-token"
                    and attrs.get("scope") == "calendar"
                ):
                    item.load_secret_sync(None)
                    sec = item.get_secret()
                    if sec is not None:
                        refresh_token = sec.get_text()
                        break
            if refresh_token:
                break

        if not refresh_token:
            return None

        req = urllib.request.Request(
            "https://api.noctalia.dev/v1/calendar/oauth/google/refresh",
            data=json.dumps({"refresh_token": refresh_token}).encode("utf-8"),
            headers={"Content-Type": "application/json", "User-Agent": "noctalia-shell"},
        )
        with urllib.request.urlopen(req, timeout=8.0) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        token = data.get("access_token")
        expires_at = float(data.get("expires_at") or (now + 3000))
        if token:
            _CALENDAR_CACHE["access_token"] = token
            _CALENDAR_CACHE["expires_at"] = expires_at
            return str(token)
    except Exception:
        return None
    return None


def get_calendar_events_summary() -> str:
    """Busca os eventos de hoje e dos próximos 7 dias no Google Calendar via Noctalia."""
    now_ts = time.time()
    if (
        _CALENDAR_CACHE["events_summary"]
        and (now_ts - float(_CALENDAR_CACHE["events_fetched_at"])) < 180
    ):
        return str(_CALENDAR_CACHE["events_summary"])

    token = _get_noctalia_google_token()
    if not token:
        return "Calendário Google do Noctalia não disponível no momento."

    try:
        now_local = datetime.now().astimezone()
        start_of_today = now_local.replace(hour=0, minute=0, second=0, microsecond=0)
        tmin = start_of_today.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        tmax = (start_of_today + timedelta(days=7)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        url = (
            "https://www.googleapis.com/calendar/v3/calendars/primary/events"
            f"?singleEvents=true&orderBy=startTime&timeMin={tmin}&timeMax={tmax}&maxResults=20"
        )
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
        with urllib.request.urlopen(req, timeout=8.0) as resp:
            data = json.loads(resp.read().decode("utf-8"))

        items = data.get("items") or []
        if not items:
            summary = "Nenhum compromisso encontrado no Google Calendar para os próximos 7 dias."
            _CALENDAR_CACHE["events_summary"] = summary
            _CALENDAR_CACHE["events_fetched_at"] = now_ts
            return summary

        today_str = now_local.strftime("%Y-%m-%d")
        tomorrow_str = (now_local + timedelta(days=1)).strftime("%Y-%m-%d")

        today_events: list[str] = []
        tomorrow_events: list[str] = []
        upcoming_events: list[str] = []

        for ev in items:
            title = ev.get("summary") or "(Sem título)"
            start_obj = ev.get("start") or {}
            dt_raw = start_obj.get("dateTime") or start_obj.get("date") or ""
            if "T" in dt_raw:
                try:
                    dt = datetime.fromisoformat(dt_raw.replace("Z", "+00:00")).astimezone()
                    date_key = dt.strftime("%Y-%m-%d")
                    when = dt.strftime("%H:%M")
                    date_label = dt.strftime("%d/%m (%a) %H:%M")
                except Exception:
                    date_key = dt_raw[:10]
                    when = dt_raw[11:16]
                    date_label = dt_raw[:16]
            else:
                date_key = dt_raw[:10]
                when = "dia todo"
                date_label = f"{dt_raw} (dia todo)"

            if date_key == today_str:
                today_events.append(f"{when} - {title}")
            elif date_key == tomorrow_str:
                tomorrow_events.append(f"{when} - {title}")
            else:
                upcoming_events.append(f"{date_label} - {title}")

        parts: list[str] = ["Agenda Google Calendar (sincronizada via Noctalia):"]
        if today_events:
            parts.append("Hoje (" + now_local.strftime("%d/%m") + "): " + " | ".join(today_events))
        else:
            parts.append("Hoje (" + now_local.strftime("%d/%m") + "): nenhum evento.")

        if tomorrow_events:
            parts.append(
                "Amanhã (" + (now_local + timedelta(days=1)).strftime("%d/%m") + "): "
                + " | ".join(tomorrow_events)
            )
        if upcoming_events:
            parts.append("Próximos dias: " + " | ".join(upcoming_events[:8]))

        summary = "\n".join(parts)
        _CALENDAR_CACHE["events_summary"] = summary
        _CALENDAR_CACHE["events_fetched_at"] = now_ts
        return summary
    except Exception:
        return "Não consegui consultar os eventos do Google Calendar agora."


# ==============================================================================
# 3. STATUS DE ÁUDIO, DESEMPENHO, BATERIA, REDE E HYPRLAND
# ==============================================================================

def get_audio_status() -> str:
    sink = _run_cmd(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"])
    src = _run_cmd(["wpctl", "get-volume", "@DEFAULT_AUDIO_SOURCE@"])

    def _parse_wpctl(raw: str) -> str:
        if not raw:
            return "desconhecido"
        muted = "MUTED" in raw
        m = re.search(r"([0-9]+(?:\.[0-9]+)?)", raw)
        pct = int(round(float(m.group(1)) * 100)) if m else 0
        return f"{pct}% ({'mutado' if muted else 'ativo'})"

    return f"Áudio (PipeWire/Noctalia): Som em {_parse_wpctl(sink)} | Microfone em {_parse_wpctl(src)}."


def get_system_performance_status() -> str:
    # CPU Load
    try:
        load1, load5, _ = Path("/proc/loadavg").read_text().split()[:3]
    except Exception:
        load1, load5 = "?", "?"

    # RAM
    ram_str = ""
    try:
        mem: dict[str, int] = {}
        for line in Path("/proc/meminfo").read_text().splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                mem[k.strip()] = int(v.strip().split()[0])
        total_mb = mem.get("MemTotal", 0) / 1024.0
        avail_mb = mem.get("MemAvailable", 0) / 1024.0
        used_mb = max(0.0, total_mb - avail_mb)
        pct = (used_mb / total_mb * 100.0) if total_mb else 0.0
        ram_str = f"RAM: {used_mb:.0f} MB / {total_mb:.0f} MB ({pct:.0f}%)"
    except Exception:
        ram_str = "RAM: indisponível"

    # Temperatura da CPU
    temps: list[float] = []
    for p in Path("/sys/class/thermal").glob("thermal_zone*/temp"):
        try:
            val = int(p.read_text().strip()) / 1000.0
            if 10.0 < val < 120.0:
                temps.append(val)
        except Exception:
            pass
    temp_str = f"Temp CPU: {max(temps):.0f}°C" if temps else ""

    # Bateria
    bat_str = ""
    for bat in Path("/sys/class/power_supply").glob("BAT*"):
        try:
            cap = (bat / "capacity").read_text().strip()
            st = (bat / "status").read_text().strip()
            st_pt = {
                "Charging": "carregando",
                "Discharging": "descarregando",
                "Full": "cheia",
                "Not charging": "conectada",
            }.get(st, st)
            bat_str = f"Bateria: {cap}% ({st_pt})"
            break
        except Exception:
            pass

    wifi = _run_cmd(["noctalia", "msg", "wifi-status"]) or "on"
    bt = _run_cmd(["noctalia", "msg", "bluetooth-status"]) or "off"

    pieces = [f"Carga CPU: {load1} (1m)", ram_str]
    if temp_str:
        pieces.append(temp_str)
    if bat_str:
        pieces.append(bat_str)
    pieces.append(f"Wi-Fi: {wifi} | Bluetooth: {bt}")
    return "Desempenho do Sistema: " + " | ".join(pieces) + "."


def get_hyprland_status() -> str:
    win_raw = _run_cmd(["hyprctl", "activewindow", "-j"])
    ws_raw = _run_cmd(["hyprctl", "workspaces", "-j"])
    active_title = "Área de trabalho"
    active_ws = 1
    try:
        if win_raw:
            w = json.loads(win_raw)
            active_title = w.get("title") or w.get("class") or "Área de trabalho"
            active_ws = (w.get("workspace") or {}).get("id", 1)
    except Exception:
        pass

    ws_count = 1
    try:
        if ws_raw:
            ws_count = len(json.loads(ws_raw))
    except Exception:
        pass
    return f"Hyprland: Workspace ativo #{active_ws} ({ws_count} abertos) | Janela em foco: {active_title}."


# ==============================================================================
# 4. COMANDOS DIRETOS DE CONTROLE DO DESKTOP (NOCTALIA IPC)
# ==============================================================================

def try_execute_desktop_command(user_text: str) -> str | None:
    """
    Detecta comandos diretos para o Noctalia/Hyprland (volume, brilho, mídia,
    wallpaper, luz noturna, não perturbe, abrir calendário/configurações) e
    executa imediatamente, retornando uma resposta natural em português.
    """
    norm = _strip_accents(user_text.strip().lower())

    # Ignora se for apenas uma pergunta de estado ("qual o volume?", "como está o brilho?")
    is_status_question = any(
        norm.startswith(q)
        for q in ("qual ", "como esta", "como ta", "quanto ", "quantos ", "me diz ")
    )
    if is_status_question:
        return None

    # --- 1. VOLUME / SOM / MICROFONE ---
    if any(w in norm for w in ("microfone", "mic")):
        if any(w in norm for w in ("muta", "mute", "desmuta", "silencia", "alterna")):
            _run_cmd(["noctalia", "msg", "mic-mute"])
            return f"Pronto, alternei o mute do microfone no Noctalia! ({get_audio_status()})"
        m_num = re.search(r"(\d{1,3})\s*%?", norm)
        if m_num and any(w in norm for w in ("volume", "coloca", "deixa", "ajusta", "seta", "para")):
            val = max(0, min(100, int(m_num.group(1))))
            _run_cmd(["noctalia", "msg", "mic-volume-set", str(val)])
            return f"Volume do microfone ajustado para {val}% no Noctalia."

    if any(w in norm for w in ("volume", "som", "audio")):
        if any(w in norm for w in ("desmuta", "ativar som", "liga o som")):
            st = _run_cmd(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"])
            if "MUTED" in st:
                _run_cmd(["noctalia", "msg", "volume-mute"])
            return f"Som ativado! ({get_audio_status()})"
        if any(w in norm for w in ("muta", "mute", "silencia", "tira o som", "sem som")):
            _run_cmd(["noctalia", "msg", "volume-mute"])
            return f"Alternei o mute do áudio no Noctalia! ({get_audio_status()})"
        m_num = re.search(r"(\d{1,3})\s*%?", norm)
        if m_num and any(
            w in norm for w in ("em", "para", "coloca", "deixa", "seta", "ajusta", "volume", "som")
        ):
            val = max(0, min(100, int(m_num.group(1))))
            _run_cmd(["noctalia", "msg", "volume-set", str(val)])
            return f"Volume ajustado para {val}% pelo Noctalia!"
        if any(w in norm for w in ("aumenta", "sobe", "mais alto", "subir")):
            _run_cmd(["noctalia", "msg", "volume-up", "10"])
            return f"Aumentei o volume em 10%! ({get_audio_status()})"
        if any(w in norm for w in ("abaixa", "baixa", "diminui", "mais baixo", "desce")):
            _run_cmd(["noctalia", "msg", "volume-down", "10"])
            return f"Abaixei o volume em 10%! ({get_audio_status()})"

    # --- 2. BRILHO DA TELA ---
    if "brilho" in norm:
        m_num = re.search(r"(\d{1,3})\s*%?", norm)
        if m_num:
            val = max(5, min(100, int(m_num.group(1))))
            _run_cmd(["noctalia", "msg", "brightness-set", str(val)])
            return f"Brilho da tela ajustado para {val}% no Noctalia!"
        if any(w in norm for w in ("aumenta", "sobe", "mais")):
            _run_cmd(["noctalia", "msg", "brightness-up", "10"])
            return "Aumentei o brilho da tela em 10%!"
        if any(w in norm for w in ("abaixa", "baixa", "diminui", "menos")):
            _run_cmd(["noctalia", "msg", "brightness-down", "10"])
            return "Diminuí o brilho da tela em 10%!"

    # --- 3. MÍDIA (BUSCA NO SPOTIFY / PLAY / PAUSE / NEXT / PREVIOUS) ---
    m_song = re.search(
        r"(?:coloc[ae]\s+(?:pra|para)\s+tocar|bot[ae]\s+(?:pra|para)\s+tocar|toc(?:a|ar)|toque|ouvir|reproduz(?:a|ir)?)\s+(?:a\s+musica\s+|o\s+som\s+)?(.+?)(?:\s+no\s+(?:meu\s+)?spotify|\s+no\s+player)?$",
        user_text.strip(),
        flags=re.IGNORECASE,
    )
    if m_song:
        candidate_song = re.sub(r"^(?:ela|essa|a\s+musica)\s+", "", m_song.group(1).strip(" .,!?\"'"), flags=re.IGNORECASE)
        candidate_song = candidate_song.replace('"', "").replace("'", "").strip()
        if candidate_song and candidate_song.lower() not in (
            "musica", "música", "midia", "mídia", "spotify", "algo", "alguma coisa", "o spotify", "a musica", "a música", "pra tocar", "para tocar"
        ):
            from alicia.services.media import MediaService

            _, msg = MediaService().play_spotify_query(candidate_song)
            return msg

    if any(w in norm for w in ("musica", "midia", "player", "spotify", "video")):
        if any(w in norm for w in ("proxima", "proximo", "pula", "avanca", "next")):
            _run_cmd(["playerctl", "next"])
            return "Pulei para a próxima faixa!"
        if any(w in norm for w in ("anterior", "volta", "previous")):
            _run_cmd(["playerctl", "previous"])
            return "Voltei para a faixa anterior!"
        if any(w in norm for w in ("pausa", "pause", "continua", "retoma")) or norm in (
            "play", "da play", "dar play", "toca a musica", "pausa a musica", "play no spotify", "pausa o spotify"
        ):
            _run_cmd(["playerctl", "play-pause"])
            return "Alternei reprodução/pausa da mídia!"

    # --- 4. WALLPAPER / PAPEL DE PAREDE ---
    if any(w in norm for w in ("wallpaper", "papel de parede", "plano de fundo")):
        if any(w in norm for w in ("aleatorio", "random", "sorteia")):
            _run_cmd(["noctalia", "msg", "wallpaper-random"])
            return "Coloquei um papel de parede aleatório no Noctalia!"
        if any(w in norm for w in ("anterior", "volta")):
            _run_cmd(["noctalia", "msg", "wallpaper-previous"])
            return "Voltei para o papel de parede anterior!"
        if any(w in norm for w in ("troca", "muda", "proximo", "outro", "altera")):
            _run_cmd(["noctalia", "msg", "wallpaper-next"])
            return "Troquei para o próximo papel de parede no Noctalia!"

    # --- 5. LUZ NOTURNA / NÃO PERTURBE / TEMA ---
    if "luz noturna" in norm or "nightlight" in norm or "filtro azul" in norm:
        _run_cmd(["noctalia", "msg", "nightlight-force-toggle"])
        return "Alternei o modo de Luz Noturna no Noctalia!"

    if "nao perturbe" in norm or "dnd" in norm:
        _run_cmd(["noctalia", "msg", "notification-dnd-toggle"])
        return "Alternei o modo Não Perturbe das notificações no Noctalia!"

    # --- 6. ABRIR PAINÉIS DO NOCTALIA ---
    if any(w in norm for w in ("abre", "abrir", "mostra", "mostrar")):
        if any(w in norm for w in ("calendario", "agenda")) and "painel" in norm:
            _run_cmd(["noctalia", "msg", "panel-toggle", "control-center", "calendar"])
            return "Abri o painel de calendário do Noctalia!"
        if "configurac" in norm and "noctalia" in norm:
            _run_cmd(["noctalia", "msg", "settings-toggle"])
            return "Abri as configurações do Noctalia!"

    return None


# ==============================================================================
# 5. INJEÇÃO DE CONTEXTO REAL DO DESKTOP PARA A LLM
# ==============================================================================

def build_desktop_context_for_query(user_text: str) -> str:
    """
    Inspeciona a pergunta do usuário e coleta apenas os dados relevantes do
    Noctalia / Hyprland / Google Calendar / Sistema para injetar na LLM.
    """
    norm = _strip_accents(user_text.lower())
    blocks: list[str] = []

    # 1. Clima / Tempo / Temperatura / Chuva / Presidente Epitácio
    if any(
        w in norm
        for w in (
            "clima", "tempo", "temperatura", "chov", "chuva", "frio", "calor",
            "previsao", "epitacio", "sol", "vento", "umidade", "graus",
        )
    ):
        blocks.append(get_weather_info(user_text))

    # 2. Agenda / Google Calendar / Aulas / Compromissos
    if any(
        w in norm
        for w in (
            "agenda", "calendario", "compromisso", "evento", "reuniao", "aula",
            "aulas", "horario de aula", "que eu tenho hoje", "tenho amanha",
            "meu dia", "minha semana", "faculdade", "materia", "prova",
        )
    ):
        blocks.append(get_calendar_events_summary())

    # 3. Áudio / Volume / Microfone
    if any(w in norm for w in ("volume", "audio", "som", "microfone", "mutado", "mute")):
        blocks.append(get_audio_status())

    # 4. Desempenho / CPU / RAM / Bateria / Temperatura do PC / Wi-Fi / Bluetooth
    if any(
        w in norm
        for w in (
            "cpu", "ram", "memoria", "desempenho", "bateria", "carregando",
            "processador", "uso de", "wifi", "wi-fi", "bluetooth", "rede",
            "sistema", "notebook", "pc", "quente", "esquentando",
        )
    ):
        blocks.append(get_system_performance_status())

    # 5. Hyprland / Workspace / Janelas / Noctalia
    if any(
        w in norm
        for w in ("hyprland", "workspace", "janela", "noctalia", "area de trabalho", "desktop")
    ):
        blocks.append(get_hyprland_status())

    return "\n\n".join(blocks)
