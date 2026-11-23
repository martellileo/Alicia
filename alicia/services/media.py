"""
Serviço de mídia (MPRIS via `playerctl`).

Lê o que está tocando (título, artista, álbum, capa, duração, posição, volume)
e controla play/pause, anterior/próxima, seek e volume do player ativo.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import time
import urllib.parse
import urllib.request

ART_CACHE_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "art_cache"

_SEP = "\x1f"
_FORMAT = _SEP.join(
    [
        "{{playerName}}",
        "{{status}}",
        "{{xesam:title}}",
        "{{xesam:artist}}",
        "{{xesam:album}}",
        "{{mpris:artUrl}}",
        "{{mpris:length}}",
        "{{position}}",
        "{{volume}}",
    ]
)


def _run(args: list[str], timeout: float = 1.5) -> tuple[int, str]:
    try:
        res = subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False)
        return res.returncode, (res.stdout or "").strip()
    except Exception:
        return 1, ""


class MediaService:
    """Wrapper fino e tolerante a falhas em volta do `playerctl`."""

    def __init__(self) -> None:
        self.available = shutil.which("playerctl") is not None
        self.preferred_player: str | None = None

    # --- leitura ---

    def list_players(self) -> list[str]:
        if not self.available:
            return []
        code, out = _run(["playerctl", "-l"])
        if code != 0 or not out:
            return []
        return [p.strip() for p in out.splitlines() if p.strip()]

    def _player_args(self) -> list[str]:
        players = self.list_players()
        if self.preferred_player and self.preferred_player in players:
            return ["-p", self.preferred_player]
        return []

    def get_state(self) -> dict | None:
        """Estado atual do player ou None se nada estiver tocando/aberto."""
        if not self.available:
            return None
        code, out = _run(["playerctl", *self._player_args(), "metadata", "--format", _FORMAT])
        if code != 0 or not out:
            return None
        parts = out.split(_SEP)
        if len(parts) < 9:
            return None
        player, status, title, artist, album, art, length, position, volume = parts[:9]

        def _us_to_s(raw: str) -> float:
            try:
                return max(0.0, float(raw) / 1_000_000.0)
            except ValueError:
                return 0.0

        try:
            vol = float(volume)
        except ValueError:
            vol = -1.0

        return {
            "player": player,
            "status": status,  # Playing / Paused / Stopped
            "title": title or "Sem título",
            "artist": artist,
            "album": album,
            "art_url": art,
            "length": _us_to_s(length),
            "position": _us_to_s(position),
            "volume": vol,
        }

    def resolve_art(self, art_url: str) -> str | None:
        """Retorna um caminho local para a capa (baixa e guarda em cache se for http)."""
        if not art_url:
            return None
        if art_url.startswith("file://"):
            path = urllib.parse.unquote(art_url[7:])
            return path if Path(path).exists() else None
        if art_url.startswith(("http://", "https://")):
            ART_CACHE_DIR.mkdir(parents=True, exist_ok=True)
            name = hashlib.sha1(art_url.encode("utf-8")).hexdigest()[:20]
            dest = ART_CACHE_DIR / name
            if dest.exists():
                return str(dest)
            try:
                req = urllib.request.Request(art_url, headers={"User-Agent": "Alicia/2.0"})
                with urllib.request.urlopen(req, timeout=5.0) as r:
                    dest.write_bytes(r.read())
                return str(dest)
            except Exception:
                return None
        return None

    # --- controle ---

    def _cmd(self, *args: str) -> None:
        if self.available:
            _run(["playerctl", *self._player_args(), *args])

    def play_pause(self) -> None:
        self._cmd("play-pause")

    def next(self) -> None:
        self._cmd("next")

    def previous(self) -> None:
        self._cmd("previous")

    def seek_to(self, seconds: float) -> None:
        self._cmd("position", f"{max(0.0, seconds):.2f}")

    def set_volume(self, fraction: float) -> None:
        self._cmd("volume", f"{min(1.0, max(0.0, fraction)):.2f}")

    # --- busca e reprodução direta no Spotify via MPRIS OpenUri ---

    def _ensure_spotify_running(self) -> bool:
        players = self.list_players()
        if any("spotify" in p.lower() for p in players):
            return True
        cmd = "spotify-launcher" if shutil.which("spotify-launcher") else "spotify"
        if not shutil.which(cmd):
            return False
        subprocess.Popen(
            [cmd],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        for _ in range(16):
            time.sleep(0.35)
            if any("spotify" in p.lower() for p in self.list_players()):
                time.sleep(0.4)
                return True
        return False

    @staticmethod
    def _resolve_spotify_track(query: str) -> tuple[str | None, str]:
        """Busca o ID da faixa no Spotify e retorna (track_id, titulo_legivel)."""
        try:
            url = "https://html.duckduckgo.com/html/?q=" + urllib.parse.quote(
                f"site:open.spotify.com/track {query}"
            )
            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0"
                },
            )
            with urllib.request.urlopen(req, timeout=6.0) as r:
                html = r.read().decode("utf-8", errors="ignore")
            tracks = re.findall(r"open\.spotify\.com/(?:intl-[a-z]{2}/)?track/([A-Za-z0-9]{22})", html)
            if not tracks:
                return None, query
            tid = tracks[0]
            title = query
            try:
                oembed_url = f"https://open.spotify.com/oembed?url=https://open.spotify.com/track/{tid}"
                with urllib.request.urlopen(oembed_url, timeout=4.0) as orsp:
                    odata = json.loads(orsp.read().decode("utf-8"))
                    title = odata.get("title") or query
            except Exception:
                pass
            return tid, title
        except Exception:
            return None, query

    def play_spotify_query(self, query: str) -> tuple[bool, str]:
        """Abre o Spotify se necessário, localiza a música e dá play via MPRIS OpenUri."""
        clean_q = query.strip()
        if not clean_q:
            self.play_pause()
            return True, "Reprodução/pausa alternada."

        if not self._ensure_spotify_running():
            return False, "Não consegui iniciar o Spotify."

        track_id, title = self._resolve_spotify_track(clean_q)
        uri = f"spotify:track:{track_id}" if track_id else f"spotify:search:{ urllib.parse.quote(clean_q) }"

        code, _ = _run(
            [
                "gdbus",
                "call",
                "--session",
                "--dest",
                "org.mpris.MediaPlayer2.spotify",
                "--object-path",
                "/org/mpris/MediaPlayer2",
                "--method",
                "org.mpris.MediaPlayer2.Player.OpenUri",
                uri,
            ],
            timeout=3.0,
        )
        if code == 0 and track_id:
            # Se o Spotify acabou de abrir, garante que iniciou o playback; senão tenta Play()
            time.sleep(0.5)
            _, st = _run(["playerctl", "-p", "spotify", "status"])
            if st != "Playing":
                _run(["playerctl", "-p", "spotify", "play"])
            return True, f"Tocando '{title}' no Spotify! 🎵"
        if code == 0:
            return True, f"Abri a busca por '{clean_q}' no Spotify!"
        return False, f"Não consegui reproduzir '{clean_q}' no Spotify."


def fmt_time(seconds: float) -> str:
    seconds = int(max(0, seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"
