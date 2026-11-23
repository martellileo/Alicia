"""
Agenda da Alicia: eventos do Google Calendar (somente leitura, via credencial do
Noctalia) + tarefas/lembretes locais (leitura e escrita, em data/tasks.json).

O token OAuth que o Noctalia guarda tem escopo `calendar.readonly`, então itens
novos criados pela Alicia ficam como tarefas locais, exibidos junto da agenda.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date, datetime, time as dtime, timedelta, timezone
import json
from pathlib import Path
import re
import subprocess
import threading
import time
from typing import Any
import urllib.parse
import urllib.request
import uuid

DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data"
TASKS_FILE = DATA_DIR / "tasks.json"

WEEKDAYS_PT = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]
WEEKDAYS_SHORT = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]
MONTHS_PT = [
    "janeiro", "fevereiro", "março", "abril", "maio", "junho",
    "julho", "agosto", "setembro", "outubro", "novembro", "dezembro",
]


@dataclass
class Task:
    title: str
    due_date: str | None = None  # "YYYY-MM-DD"
    due_time: str | None = None  # "HH:MM"
    done: bool = False
    notified: bool = False
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    created_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))

    def due_datetime(self) -> datetime | None:
        if not self.due_date:
            return None
        t = dtime.fromisoformat(self.due_time) if self.due_time else dtime(9, 0)
        return datetime.combine(date.fromisoformat(self.due_date), t)


def parse_natural_task(text: str, base_day: date | None = None) -> Task:
    """
    Extrai data/hora de frases como:
    "comprar pão amanhã 14h", "prova 20/11 às 8:30", "ligar pra mãe sexta", "reunião hoje 19h".
    """
    today = date.today()
    raw = " " + text.strip() + " "
    low = raw.lower()
    due_date: date | None = None
    due_time: str | None = None

    def _cut(m: re.Match[str]) -> None:
        nonlocal raw, low
        raw = raw[: m.start()] + " " + raw[m.end():]
        low = raw.lower()

    m = re.search(r"\s(?:às|as|@)?\s*(\d{1,2})(?:[:h](\d{2})|h)\b", low)
    if m:
        hh = int(m.group(1))
        mm = int(m.group(2) or 0)
        if 0 <= hh < 24 and 0 <= mm < 60:
            due_time = f"{hh:02d}:{mm:02d}"
            _cut(m)

    m_rel = re.search(r"\bdaqui\s+a\s+(pouco|(\d+)\s*(min(?:uto)?s?|h(?:oras?)?))\b", low)
    if m_rel:
        if m_rel.group(1) == "pouco":
            target_dt = datetime.now() + timedelta(minutes=30)
        else:
            amt = int(m_rel.group(2))
            unit = m_rel.group(3)
            delta = timedelta(hours=amt) if unit.startswith("h") else timedelta(minutes=amt)
            target_dt = datetime.now() + delta
        due_date = target_dt.date()
        due_time = target_dt.strftime("%H:%M")
        _cut(m_rel)

    m = re.search(r"\s(hoje|amanhã|amanha|depois de amanhã|depois de amanha)\b", low)
    if m:
        word = m.group(1)
        offset = 0 if word == "hoje" else (2 if word.startswith("depois") else 1)
        due_date = today + timedelta(days=offset)
        _cut(m)
    else:
        m = re.search(r"\s(?:dia\s+)?(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b", low)
        if m:
            d, mo = int(m.group(1)), int(m.group(2))
            y = int(m.group(3)) if m.group(3) else today.year
            if y < 100:
                y += 2000
            try:
                due_date = date(y, mo, d)
                if not m.group(3) and due_date < today:
                    due_date = date(y + 1, mo, d)
                _cut(m)
            except ValueError:
                pass
        else:
            m = re.search(
                r"\s(?:na\s+|no\s+|nesta\s+|neste\s+)?(segunda|terça|terca|quarta|quinta|sexta|sábado|sabado|domingo)(?:-feira)?\b",
                low,
            )
            if m:
                name = m.group(1).replace("terca", "terça").replace("sabado", "sábado")
                target = WEEKDAYS_PT.index(name)
                delta = (target - today.weekday()) % 7 or 7
                due_date = today + timedelta(days=delta)
                _cut(m)

    if due_date is None and (due_time or base_day):
        due_date = base_day or today
        if due_time and base_day is None:
            hh, mm = map(int, due_time.split(":"))
            if datetime.combine(today, dtime(hh, mm)) < datetime.now():
                due_date = today + timedelta(days=1)

    title = re.sub(r"\s+", " ", raw).strip(" -,.")
    title = re.sub(r"^(?:me\s+lembr[ae]\s+(?:de\s+)?|lembrete:?\s*)", "", title, flags=re.I)
    return Task(
        title=title[:1].upper() + title[1:] if title else "Tarefa",
        due_date=due_date.isoformat() if due_date else None,
        due_time=due_time,
    )


class AgendaService:
    """Mescla eventos do Google Calendar com tarefas locais."""

    def __init__(self, tasks_file: Path = TASKS_FILE) -> None:
        self.tasks_file = tasks_file
        self._lock = threading.Lock()
        self.tasks: list[Task] = self._load()
        self._events_cache: dict[tuple[str, str], tuple[float, list[dict[str, Any]]]] = {}
        self._notified_google: set[tuple[str, str, str]] = set()
        self.google_status = "não sincronizado"

    # ---------------- Tarefas locais ----------------

    def _load(self) -> list[Task]:
        try:
            data = json.loads(self.tasks_file.read_text(encoding="utf-8"))
            return [Task(**t) for t in data.get("tasks", [])]
        except Exception:
            return []

    def reload(self) -> None:
        with self._lock:
            self.tasks = self._load()

    def save(self) -> None:
        with self._lock:
            self.tasks_file.parent.mkdir(parents=True, exist_ok=True)
            payload = {"tasks": [asdict(t) for t in self.tasks]}
            self.tasks_file.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def add_task(self, title: str, due_date: str | None = None, due_time: str | None = None) -> Task:
        task = Task(title=title.strip(), due_date=due_date, due_time=due_time)
        self.tasks.append(task)
        self.save()
        return task

    def add_from_text(self, text: str, base_day: date | None = None) -> Task:
        task = parse_natural_task(text, base_day)
        norm_title = re.sub(r"\s+", " ", task.title.strip().lower())
        for existing in self.tasks:
            if not existing.done and re.sub(r"\s+", " ", existing.title.strip().lower()) == norm_title:
                if task.due_date and not existing.due_date:
                    existing.due_date = task.due_date
                if task.due_time and not existing.due_time:
                    existing.due_time = task.due_time
                self.save()
                return existing
        self.tasks.append(task)
        self.save()
        return task

    def toggle_task(self, task_id: str) -> None:
        for t in self.tasks:
            if t.id == task_id:
                t.done = not t.done
        self.save()

    def delete_task(self, task_id: str) -> None:
        self.tasks = [t for t in self.tasks if t.id != task_id]
        self.save()

    def find_task(self, query: str) -> Task | None:
        q = query.strip().lower()
        for t in self.tasks:
            if t.id == q or q in t.title.lower():
                return t
        return None

    def pending_count(self) -> int:
        return sum(1 for t in self.tasks if not t.done)

    def due_reminders(self) -> list[Task]:
        """Tarefas com horário vencido ainda não notificadas (marca como notificadas)."""
        now = datetime.now()
        fired: list[Task] = []
        for t in self.tasks:
            if t.done or t.notified or not t.due_time:
                continue
            dt = t.due_datetime()
            if dt and dt <= now and (now - dt) < timedelta(hours=6):
                t.notified = True
                fired.append(t)
        if fired:
            self.save()
        return fired

    def upcoming_google_alerts(self, minutes_ahead: int = 15) -> list[dict[str, Any]]:
        """Retorna eventos do Google Calendar começando nos próximos `minutes_ahead` min (uma vez cada)."""
        today = date.today()
        now = datetime.now()
        events = self.fetch_google_events(today, today + timedelta(days=1))
        alerts: list[dict[str, Any]] = []
        for ev in events:
            start_str = ev.get("start")
            ev_date = ev.get("date")
            title = ev.get("title") or "Evento"
            if not start_str or not ev_date:
                continue
            key = (str(ev_date), str(start_str), str(title))
            if key in self._notified_google:
                continue
            try:
                ev_dt = datetime.combine(date.fromisoformat(ev_date), dtime.fromisoformat(start_str))
            except Exception:
                continue
            delta_min = (ev_dt - now).total_seconds() / 60.0
            if 0.0 <= delta_min <= float(minutes_ahead):
                self._notified_google.add(key)
                alerts.append(
                    {
                        "title": title,
                        "start": start_str,
                        "minutes": max(1, int(round(delta_min))),
                    }
                )
        return alerts

    @staticmethod
    def notify(title: str, body: str) -> None:
        try:
            subprocess.Popen(
                ["notify-send", "-a", "Alicia", "-i", "appointment-soon", title, body],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except Exception:
            pass

    # ---------------- Google Calendar ----------------

    def fetch_google_events(self, start: date, end: date) -> list[dict[str, Any]]:
        """Eventos de todos os calendários visíveis entre [start, end)."""
        key = (start.isoformat(), end.isoformat())
        cached = self._events_cache.get(key)
        if cached and time.time() - cached[0] < 180:
            return cached[1]

        from alicia.desktop import _get_noctalia_google_token

        token = _get_noctalia_google_token()
        if not token:
            self.google_status = "Google Calendar indisponível"
            return cached[1] if cached else []

        headers = {"Authorization": f"Bearer {token}"}
        tz = datetime.now().astimezone().tzinfo
        tmin = datetime.combine(start, dtime.min, tz).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        tmax = datetime.combine(end, dtime.min, tz).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        events: list[dict[str, Any]] = []
        try:
            req = urllib.request.Request(
                "https://www.googleapis.com/calendar/v3/users/me/calendarList?minAccessRole=reader",
                headers=headers,
            )
            with urllib.request.urlopen(req, timeout=8.0) as r:
                calendars = json.loads(r.read().decode("utf-8")).get("items", [])

            for cal in calendars:
                if cal.get("selected") is False:
                    continue
                cal_id = urllib.parse.quote(cal["id"], safe="")
                url = (
                    f"https://www.googleapis.com/calendar/v3/calendars/{cal_id}/events"
                    f"?singleEvents=true&orderBy=startTime&timeMin={tmin}&timeMax={tmax}&maxResults=100"
                )
                req = urllib.request.Request(url, headers=headers)
                with urllib.request.urlopen(req, timeout=8.0) as r:
                    items = json.loads(r.read().decode("utf-8")).get("items", [])
                for ev in items:
                    s = ev.get("start") or {}
                    e = ev.get("end") or {}
                    if "dateTime" in s:
                        sdt = datetime.fromisoformat(s["dateTime"].replace("Z", "+00:00")).astimezone()
                        edt = datetime.fromisoformat(
                            (e.get("dateTime") or s["dateTime"]).replace("Z", "+00:00")
                        ).astimezone()
                        day, t_start, t_end = sdt.date().isoformat(), sdt.strftime("%H:%M"), edt.strftime("%H:%M")
                    else:
                        day, t_start, t_end = s.get("date", ""), None, None
                    events.append(
                        {
                            "source": "google",
                            "title": ev.get("summary") or "(Sem título)",
                            "date": day,
                            "start": t_start,
                            "end": t_end,
                            "location": ev.get("location") or "",
                            "calendar": cal.get("summaryOverride") or cal.get("summary", ""),
                            "color": cal.get("backgroundColor") or "#3b82f6",
                        }
                    )
            self.google_status = "sincronizado com Google Calendar"
        except Exception:
            self.google_status = "falha ao sincronizar Google Calendar"
            return cached[1] if cached else []

        self._events_cache[key] = (time.time(), events)
        return events

    # ---------------- Visão combinada ----------------

    def combined(self, start: date, end: date, include_google: bool = True) -> list[dict[str, Any]]:
        """Itens ordenados (eventos Google + tarefas locais) entre [start, end) + tarefas sem data."""
        items: list[dict[str, Any]] = []
        if include_google:
            items.extend(self.fetch_google_events(start, end))
        for t in self.tasks:
            if t.due_date:
                d = date.fromisoformat(t.due_date)
                if not (start <= d < end):
                    continue
            items.append(
                {
                    "source": "task",
                    "id": t.id,
                    "title": t.title,
                    "date": t.due_date or "",
                    "start": t.due_time,
                    "end": None,
                    "done": t.done,
                    "color": "#93b8fb",
                }
            )
        items.sort(key=lambda i: (i["date"] or "9999", i["start"] or "00:00" if i["date"] else "", i["title"]))
        return items

    def summary_for_llm(self, days: int = 7) -> str:
        today = date.today()
        items = self.combined(today, today + timedelta(days=days))
        if not items:
            return "Agenda vazia nos próximos dias e nenhuma tarefa pendente."
        lines = []
        for it in items:
            when = day_label(it["date"]) if it["date"] else "sem data"
            hour = f" {it['start']}" if it["start"] else ""
            kind = "evento" if it["source"] == "google" else ("tarefa feita" if it.get("done") else "tarefa")
            lines.append(f"- [{kind}] {when}{hour}: {it['title']}")
        return "Agenda e tarefas:\n" + "\n".join(lines[:25])


def day_label(iso_day: str) -> str:
    if not iso_day:
        return "Sem data"
    d = date.fromisoformat(iso_day)
    today = date.today()
    if d == today:
        return "Hoje"
    if d == today + timedelta(days=1):
        return "Amanhã"
    if d == today - timedelta(days=1):
        return "Ontem"
    return f"{WEEKDAYS_SHORT[d.weekday()].capitalize()}, {d.day:02d}/{d.month:02d}"
