"""
Briefing Contextual Proativo da Alicia:
combina agenda do dia, tarefas pendentes, notas recentes e último assunto aberto.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from alicia.services.notes import list_notes


def build_daily_briefing(agenda: Any, episodic: Any = None) -> dict[str, Any]:
    today = date.today()
    today_iso = today.isoformat()

    try:
        items = agenda.combined(today, today)
    except Exception:
        items = []

    events_today = [i for i in items if not i.get("done") and i.get("source") == "calendar"]
    tasks_today = [i for i in items if not i.get("done") and i.get("source") != "calendar"]

    try:
        all_pending = agenda.list_tasks(include_done=False)
        overdue = [t for t in all_pending if t.due_date and t.due_date < today_iso]
    except Exception:
        overdue = []

    notes = list_notes(limit=3)

    parts: list[str] = []
    if events_today:
        ev_str = ", ".join(
            f"{(e.get('start') + ' ') if e.get('start') else ''}{e['title']}"
            for e in events_today[:3]
        )
        parts.append(f"Hoje: {ev_str}")
    else:
        parts.append("Hoje: agenda livre")

    if overdue:
        parts.append(f"{len(overdue)} atrasada(s)")
    elif tasks_today:
        parts.append(f"{len(tasks_today)} tarefa(s) hoje")

    if notes:
        parts.append(f"Notas: {', '.join(n['title'] for n in notes[:2])}")

    last_ep_topic = ""
    recurring = []
    if episodic is not None and getattr(episodic, "episodes", None):
        last_ep = episodic.episodes[-1]
        last_ep_topic = str(last_ep.get("user", ""))[:60]
        if hasattr(episodic, "recurring_topics"):
            recurring = [t for t, _cnt in episodic.recurring_topics(min_count=3, limit=2)]

    if recurring and len(parts) < 3:
        parts.append(f"Em foco: {', '.join(recurring)}")

    hour = datetime.now().hour
    greet = "Bom dia" if hour < 12 else ("Boa tarde" if hour < 18 else "Boa noite")

    return {
        "summary": "  ·  ".join(parts),
        "events_count": len(events_today),
        "tasks_count": len(tasks_today),
        "overdue_count": len(overdue),
        "notes_count": len(notes),
        "last_topic": last_ep_topic,
        "prompt_for_chat": (
            f"{greet}! Me dê um briefing rápido e proativo de hoje com base na minha agenda, "
            "tarefas pendentes/atrasadas, notas recentes e o que estávamos vendo por último."
        ),
    }
