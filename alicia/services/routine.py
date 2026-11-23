"""
Detecção de rotina por horário e contexto de janela ativa (Hyprland).
"""

from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import subprocess
import time
from typing import Any

DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data"
ROUTINES_FILE = DATA_DIR / "routines.json"

CODING_STUDY_CLASSES = (
    "code", "codium", "cursor", "antigravity", "zed", "nvim", "vim",
    "kitty", "alacritty", "foot", "wezterm", "ghostty",
    "obsidian", "zathura", "okular", "libreoffice",
)


def get_active_window() -> tuple[str, str]:
    try:
        res = subprocess.run(
            ["hyprctl", "activewindow", "-j"],
            capture_output=True,
            text=True,
            timeout=1.5,
        )
        if res.returncode == 0 and res.stdout.strip().startswith("{"):
            data = json.loads(res.stdout)
            return str(data.get("class") or ""), str(data.get("title") or "")
    except Exception:
        pass
    return "", ""


def is_coding_or_study_window(win_class: str, win_title: str = "") -> bool:
    low_c = win_class.lower()
    low_t = win_title.lower()
    if any(k in low_c for k in CODING_STUDY_CLASSES):
        return True
    return any(k in low_t for k in ("visual studio code", "neovim", "tcc", ".pdf", ".py"))


class RoutineTracker:
    """Registra hábitos por hora do dia em data/routines.json."""

    def __init__(self, path: Path = ROUTINES_FILE) -> None:
        self.path = path
        self.data: dict[str, dict[str, int]] = self._load()
        self._last_recorded: dict[str, float] = {}

    def _load(self) -> dict[str, dict[str, int]]:
        if self.path.exists():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    return raw
            except Exception:
                pass
        return {}

    def _save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    def record(self, kind: str, min_interval_sec: float = 1200.0) -> bool:
        now = time.monotonic()
        if (now - self._last_recorded.get(kind, 0.0)) < min_interval_sec:
            return False
        self._last_recorded[kind] = now
        hour_key = f"{datetime.now().hour:02d}"
        bucket = self.data.setdefault(kind, {})
        bucket[hour_key] = int(bucket.get(hour_key, 0)) + 1
        self._save()
        return True

    def usual_at_current_hour(self, kind: str, min_hits: int = 3) -> bool:
        hour_key = f"{datetime.now().hour:02d}"
        return int(self.data.get(kind, {}).get(hour_key, 0)) >= min_hits

    def summary_for_briefing(self, is_playing_music: bool) -> str:
        if not is_playing_music and self.usual_at_current_hour("music", min_hits=3):
            return "Costuma ouvir música nesse horário"
        if self.usual_at_current_hour("coding", min_hits=3):
            return "Horário habitual de foco/código"
        return ""
