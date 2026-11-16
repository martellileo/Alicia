"""Página Agenda: Google Calendar (via Noctalia) + tarefas e lembretes locais."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING, Any

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

from alicia.services.agenda import MONTHS_PT, AgendaService, day_label  # noqa: E402
from alicia.ui.pages.base import Page, card, clear_box, icon, label, run_async  # noqa: E402

if TYPE_CHECKING:
    from alicia.ui.overlay_bar import AliciaOverlayBar

ICON_CAL = "\uf073"
ICON_GOOGLE = "\uf1a0"
ICON_TRASH = "\uf1f8"
ICON_BELL = "\uf0f3"
ICON_REFRESH = "\uf021"
ICON_PLUS = "\uf067"


class AgendaPage(Page):
    name = "agenda"
    title = "Agenda"
    nav_icon = ICON_CAL
    nav_label = "Agenda"

    UPCOMING_DAYS = 14

    def __init__(self, app: AliciaOverlayBar) -> None:
        super().__init__(app)
        self.selected_day: date | None = None
        self.items: list[dict[str, Any]] = []
        self._loading = False

        body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        self.pack_start(body, True, True, 0)

        # ----- coluna principal -----
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        body.pack_start(left, True, True, 0)

        add_row = Gtk.Box(spacing=6)
        self.entry = Gtk.Entry()
        self.entry.set_placeholder_text("Nova tarefa e Enter  ·  ex.: “dentista amanhã 14h”, “prova 20/11 8:30”")
        self.entry.get_style_context().add_class("cleo-chat-input")
        self.entry.connect("activate", lambda _e: self._add_task())
        add_row.pack_start(self.entry, True, True, 0)
        add_btn = Gtk.Button()
        add_btn.add(icon(ICON_PLUS))
        add_btn.get_style_context().add_class("send-btn")
        add_btn.connect("clicked", lambda _b: self._add_task())
        add_row.pack_start(add_btn, False, False, 0)
        left.pack_start(add_row, False, False, 0)

        self.list_header = Gtk.Box(spacing=6)
        self.range_lbl = label("", "muted")
        self.list_header.pack_start(self.range_lbl, False, False, 2)
        self.back_btn = Gtk.Button(label="ver próximos dias")
        self.back_btn.get_style_context().add_class("ghost-btn")
        self.back_btn.set_no_show_all(True)
        self.back_btn.connect("clicked", lambda _b: self._select_day(None))
        self.list_header.pack_end(self.back_btn, False, False, 0)
        left.pack_start(self.list_header, False, False, 0)

        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.get_style_context().add_class("cleo-scroll")
        self.list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        self.list_box.set_margin_end(8)
        scroll.add(self.list_box)
        left.pack_start(scroll, True, True, 0)

        # ----- coluna lateral -----
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        right.set_size_request(232, -1)
        body.pack_start(right, False, False, 0)

        cal_card = card(spacing=0)
        self.calendar = Gtk.Calendar()
        self.calendar.get_style_context().add_class("mini-cal")
        self.calendar.set_display_options(
            Gtk.CalendarDisplayOptions.SHOW_HEADING | Gtk.CalendarDisplayOptions.SHOW_DAY_NAMES
        )
        self.calendar.connect("day-selected", self._on_day_selected)
        self.calendar.connect("month-changed", lambda _c: self._load_month_marks())
        self._suppress_day_signal = False
        cal_card.pack_start(self.calendar, False, False, 0)
        right.pack_start(cal_card, False, False, 0)

        info = card(spacing=4)
        row = Gtk.Box(spacing=8)
        self.pending_val = label("0", "card-value")
        row.pack_start(self.pending_val, False, False, 0)
        row.pack_start(label("tarefas\npendentes", "muted"), False, False, 0)
        info.pack_start(row, False, False, 0)
        g_row = Gtk.Box(spacing=6)
        g_row.pack_start(icon(ICON_GOOGLE, "accent"), False, False, 0)
        self.google_lbl = label("sincronizando…", "muted", wrap=True)
        g_row.pack_start(self.google_lbl, True, True, 0)
        refresh = Gtk.Button()
        refresh.add(icon(ICON_REFRESH))
        refresh.set_tooltip_text("Atualizar agenda")
        refresh.get_style_context().add_class("icon-btn")
        refresh.connect("clicked", lambda _b: self.reload(force=True))
        g_row.pack_end(refresh, False, False, 0)
        info.pack_start(g_row, False, False, 0)
        right.pack_start(info, False, False, 0)

        # Card Pomodoro / Foco
        self._pomo_focus = True
        self._pomo_running = False
        self._pomo_secs = 25 * 60
        pomo = card(spacing=4)
        p_head = Gtk.Box(spacing=6)
        p_head.pack_start(icon("\uf017", "accent"), False, False, 0)
        self.pomo_title = label("FOCO (25 MIN)", "card-title")
        p_head.pack_start(self.pomo_title, False, False, 0)
        pomo.pack_start(p_head, False, False, 0)

        p_row = Gtk.Box(spacing=8)
        self.pomo_lbl = label("25:00", "card-value")
        p_row.pack_start(self.pomo_lbl, True, True, 0)
        self.pomo_btn = Gtk.Button(label="iniciar")
        self.pomo_btn.get_style_context().add_class("popup-btn-confirm")
        self.pomo_btn.connect("clicked", lambda _b: self._toggle_pomo())
        p_row.pack_start(self.pomo_btn, False, False, 0)
        p_rst = Gtk.Button(label="↺")
        p_rst.set_tooltip_text("Resetar timer")
        p_rst.get_style_context().add_class("ghost-btn")
        p_rst.connect("clicked", lambda _b: self._reset_pomo())
        p_row.pack_start(p_rst, False, False, 0)
        pomo.pack_start(p_row, False, False, 0)
        right.pack_start(pomo, False, False, 0)
        GLib.timeout_add_seconds(1, self._tick_pomo)

    # ---------------- ciclo de vida ----------------

    def badge(self) -> str:
        n = self.app.agenda.pending_count()
        return str(n) if n else ""

    def get_subtitle(self) -> str:
        today = date.today()
        return f"{day_label(today.isoformat())}, {today.day} de {MONTHS_PT[today.month - 1]}  ·  Google Calendar + tarefas da Alicia"

    def on_show(self) -> None:
        super().on_show()
        self.reload()

    # ---------------- dados ----------------

    def _range(self) -> tuple[date, date]:
        if self.selected_day:
            return self.selected_day, self.selected_day + timedelta(days=1)
        today = date.today()
        return today, today + timedelta(days=self.UPCOMING_DAYS)

    def reload(self, force: bool = False) -> None:
        if self._loading:
            return
        if force:
            self.app.agenda._events_cache.clear()
        self._loading = True
        start, end = self._range()
        ag = self.app.agenda

        def _fetch() -> list[dict[str, Any]]:
            return ag.combined(start, end)

        def _done(items: list[dict[str, Any]] | None) -> None:
            self._loading = False
            self.items = items or []
            self._render()
            self._load_month_marks()

        self._render_loading()
        run_async(_fetch, _done)

    def _load_month_marks(self) -> None:
        y, m0, _d = self.calendar.get_date()
        first = date(y, m0 + 1, 1)
        nxt = date(y + (m0 == 11), (m0 + 1) % 12 + 1, 1)
        ag = self.app.agenda

        def _fetch() -> set[int]:
            days = {date.fromisoformat(i["date"]).day for i in ag.combined(first, nxt) if i["date"]}
            return days

        def _done(days: set[int] | None) -> None:
            cy, cm, _ = self.calendar.get_date()
            if (cy, cm) != (y, m0):
                return
            self.calendar.clear_marks()
            for d in days or set():
                self.calendar.mark_day(d)

        run_async(_fetch, _done)

    # ---------------- render ----------------

    def _render_loading(self) -> None:
        if not self.items:
            clear_box(self.list_box)
            self.list_box.pack_start(label("Carregando agenda…", "muted"), False, False, 8)
            self.list_box.show_all()

    def _render(self) -> None:
        clear_box(self.list_box)
        ag = self.app.agenda
        self.pending_val.set_text(str(ag.pending_count()))
        self.google_lbl.set_text(ag.google_status)
        start, end = self._range()
        if self.selected_day:
            self.range_lbl.set_text(f"{day_label(start.isoformat())} · {start.strftime('%d/%m/%Y')}")
            self.back_btn.show()
        else:
            self.range_lbl.set_text(f"Próximos {self.UPCOMING_DAYS} dias")
            self.back_btn.hide()

        # tarefas atrasadas (fora do intervalo, não concluídas)
        overdue = []
        if not self.selected_day:
            today = date.today()
            for t in ag.tasks:
                if not t.done and t.due_date and date.fromisoformat(t.due_date) < today:
                    overdue.append(
                        {"source": "task", "id": t.id, "title": t.title, "date": t.due_date,
                         "start": t.due_time, "end": None, "done": False, "color": "#ef4444"}
                    )

        groups: dict[str, list[dict[str, Any]]] = {}
        if overdue:
            groups["__overdue"] = overdue
        for it in self.items:
            groups.setdefault(it["date"] or "__nodate", []).append(it)

        if not groups:
            empty = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            empty.set_valign(Gtk.Align.CENTER)
            empty.pack_start(icon("\uf274", "icon-xl", "accent"), False, False, 0)
            empty.pack_start(label("Tudo em dia!", "card-text", xalign=0.5), False, False, 0)
            empty.pack_start(label("Nenhum compromisso ou tarefa nesse período.", "muted", xalign=0.5), False, False, 0)
            self.list_box.pack_start(empty, True, True, 30)
            self.list_box.show_all()
            return

        order = sorted(groups.keys(), key=lambda k: ("0" if k == "__overdue" else "1" if k == "__nodate" else "2" + k))
        for key in order:
            if key == "__overdue":
                title = "Atrasadas"
            elif key == "__nodate":
                title = "Sem data"
            else:
                d = date.fromisoformat(key)
                title = f"{day_label(key)}  ·  {d.day} de {MONTHS_PT[d.month - 1]}" if day_label(key) in ("Hoje", "Amanhã") else day_label(key)
            self.list_box.pack_start(label(title.upper(), "day-header"), False, False, 0)
            for it in groups[key]:
                self.list_box.pack_start(self._row(it), False, False, 0)
        self.list_box.show_all()

    def _row(self, it: dict[str, Any]) -> Gtk.Widget:
        row = Gtk.Box(spacing=10)
        row.get_style_context().add_class("agenda-row")

        bar = Gtk.Box()
        bar.set_size_request(3, -1)
        rgba = Gdk.RGBA()
        rgba.parse(it.get("color") or "#3b82f6")
        bar.override_background_color(Gtk.StateFlags.NORMAL, rgba)
        row.pack_start(bar, False, False, 0)

        if it["source"] == "task":
            chk = Gtk.CheckButton()
            chk.get_style_context().add_class("task-check")
            chk.set_active(bool(it.get("done")))
            chk.set_valign(Gtk.Align.CENTER)
            chk.connect("toggled", lambda _c, tid=it["id"]: self._toggle(tid))
            row.pack_start(chk, False, False, 0)

        when = it["start"] or ("dia todo" if it["source"] == "google" else "")
        if it["start"] and it.get("end"):
            when = f"{it['start']}–{it['end']}"
        t_lbl = label(when, "agenda-time")
        t_lbl.set_width_chars(11)
        row.pack_start(t_lbl, False, False, 0)

        mid = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        mid.set_valign(Gtk.Align.CENTER)
        done = bool(it.get("done"))
        title = label(it["title"], "agenda-title-done" if done else "agenda-title", ellipsize=True)
        mid.pack_start(title, False, False, 0)
        if it["source"] == "google":
            meta = it.get("calendar", "")
            if it.get("location"):
                meta += f" · {it['location']}"
            mid.pack_start(label(meta, "agenda-meta", ellipsize=True), False, False, 0)
        elif it.get("start") and it.get("date"):
            mid.pack_start(label(f"{ICON_BELL}  lembrete", "agenda-meta"), False, False, 0)
        row.pack_start(mid, True, True, 0)

        if it["source"] == "task":
            del_btn = Gtk.Button()
            del_btn.add(icon(ICON_TRASH))
            del_btn.set_tooltip_text("Excluir tarefa")
            del_btn.get_style_context().add_class("icon-btn")
            del_btn.set_valign(Gtk.Align.CENTER)
            del_btn.connect("clicked", lambda _b, tid=it["id"]: self._delete(tid))
            row.pack_end(del_btn, False, False, 0)
        else:
            row.pack_end(icon(ICON_GOOGLE, "muted"), False, False, 4)
        return row

    # ---------------- ações ----------------

    def _add_task(self) -> None:
        text = self.entry.get_text().strip()
        if not text:
            return
        self.entry.set_text("")
        self.app.agenda.add_from_text(text, base_day=self.selected_day)
        self.app.refresh_badges()
        self.reload()

    def _toggle(self, task_id: str) -> None:
        self.app.agenda.toggle_task(task_id)
        self.app.refresh_badges()
        self.reload()

    def _delete(self, task_id: str) -> None:
        self.app.agenda.delete_task(task_id)
        self.app.refresh_badges()
        self.reload()

    def _on_day_selected(self, cal: Gtk.Calendar) -> None:
        if self._suppress_day_signal:
            return
        y, m0, d = cal.get_date()
        self._select_day(date(y, m0 + 1, d))

    def _select_day(self, day: date | None) -> None:
        self.selected_day = day
        if day is None:
            today = date.today()
            self._suppress_day_signal = True
            self.calendar.select_month(today.month - 1, today.year)
            self.calendar.select_day(today.day)
            self._suppress_day_signal = False
        self.items = []
        self.reload()

    def external_change(self) -> None:
        """Chamado quando a Alicia (LLM) altera tarefas."""
        self.app.agenda.reload()
        if self.visible_now:
            self.reload()

    # ---------------- pomodoro / foco ----------------

    def _toggle_pomo(self) -> None:
        self._pomo_running = not self._pomo_running
        self.pomo_btn.set_label("pausar" if self._pomo_running else "iniciar")

    def _reset_pomo(self) -> None:
        self._pomo_running = False
        self._pomo_focus = True
        self._pomo_secs = 25 * 60
        self.pomo_title.set_text("FOCO (25 MIN)")
        self.pomo_lbl.set_text("25:00")
        self.pomo_btn.set_label("iniciar")

    def _tick_pomo(self) -> bool:
        if not self._pomo_running:
            return True
        self._pomo_secs -= 1
        if self._pomo_secs <= 0:
            if self._pomo_focus:
                AgendaService.notify("Foco concluído!", "25 minutos completos. Hora de uma pausa de 5 min!")
                self.app.chat_page.add_bubble("🍅 Ciclo de foco (25 min) concluído! Que tal uma pausa de 5 minutos?", is_user=False)
                self._pomo_focus = False
                self._pomo_secs = 5 * 60
                self.pomo_title.set_text("PAUSA (5 MIN)")
            else:
                AgendaService.notify("Pausa encerrada!", "Pronto para voltar ao foco de 25 min?")
                self.app.chat_page.add_bubble("⚡ Pausa de 5 minutos encerrada! Pronto para o próximo bloco de foco?", is_user=False)
                self._pomo_focus = True
                self._pomo_secs = 25 * 60
                self.pomo_title.set_text("FOCO (25 MIN)")
            self._pomo_running = False
            self.pomo_btn.set_label("iniciar")
        m, s = divmod(max(0, self._pomo_secs), 60)
        self.pomo_lbl.set_text(f"{m:02d}:{s:02d}")
        return True
