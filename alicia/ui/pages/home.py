"""Página Início: dashboard vivo com saudação, Alicia interativa, agenda, player, clima e sistema."""

from __future__ import annotations

from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

from alicia.services.agenda import day_label  # noqa: E402
from alicia.services.briefing import build_daily_briefing  # noqa: E402
from alicia.services.system import system_snapshot, weather_snapshot  # noqa: E402
from alicia.ui.avatar import AvatarWidget  # noqa: E402
from alicia.ui.pages.base import Page, card, clear_box, clickable, icon, label, run_async  # noqa: E402
from alicia.ui.pages.music import AlbumArt, media_button  # noqa: E402

if TYPE_CHECKING:
    from alicia.ui.overlay_bar import AliciaOverlayBar


class HomePage(Page):
    name = "home"
    title = "Início"
    nav_icon = "\uf015"
    nav_label = "Início"

    def __init__(self, app: AliciaOverlayBar) -> None:
        super().__init__(app)
        self.set_spacing(10)

        # --- LINHA 1: Hero da Alicia + Clima + Meu PC ---
        top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self.pack_start(top_row, False, False, 0)

        # Card Hero com a Alicia animada (cuddle / bonk)
        hero = card(spacing=10, orientation=Gtk.Orientation.HORIZONTAL)
        self.hero_avatar = AvatarWidget(app, compact=False, show_badge=True)
        self.hero_avatar.set_size_request(96, 86)
        hero.pack_start(self.hero_avatar, False, False, 0)

        hero_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        hero_col.set_valign(Gtk.Align.CENTER)
        self.greet_lbl = label(app.startup_greeting_title(), "hero-greeting", wrap=True)
        self.sub_lbl = label(app.startup_greeting_sub(), "hero-sub", wrap=True, max_chars=28)
        self.mood_lbl = label("", "muted")
        self.briefing_lbl = label("Carregando briefing do dia…", "muted", ellipsize=True, max_chars=24)
        hero_col.pack_start(self.greet_lbl, False, False, 0)
        hero_col.pack_start(self.sub_lbl, False, False, 0)
        hero_col.pack_start(self.mood_lbl, False, False, 1)
        hero_col.pack_start(self.briefing_lbl, False, False, 1)

        brief_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        btn_brief = Gtk.Button(label="briefing")
        btn_brief.get_style_context().add_class("ghost-btn")
        btn_brief.connect("clicked", lambda _b: self._open_briefing_in_chat())
        brief_row.pack_start(btn_brief, False, False, 0)

        self.btn_focus = Gtk.Button(label="foco 25m")
        self.btn_focus.get_style_context().add_class("ghost-btn")
        self.btn_focus.connect("clicked", lambda _b: self.app.toggle_focus_mode(25))
        brief_row.pack_start(self.btn_focus, False, False, 0)
        hero_col.pack_start(brief_row, False, False, 2)
        hero.pack_start(hero_col, True, True, 0)
        top_row.pack_start(hero, True, True, 0)

        # Card rápido de Clima
        wx_card = card("card-clickable", spacing=4)
        wx_card.set_size_request(155, -1)
        wx_head = Gtk.Box(spacing=6)
        self.wx_icon = icon("\ue302", "accent")
        wx_head.pack_start(self.wx_icon, False, False, 0)
        wx_head.pack_start(label("CLIMA", "card-title"), False, False, 0)
        wx_card.pack_start(wx_head, False, False, 0)
        self.wx_temp = label("--°C", "card-value")
        self.wx_desc = label("carregando…", "card-text", ellipsize=True)
        self.wx_city = label("Presidente Epitácio", "muted", ellipsize=True)
        wx_card.pack_start(self.wx_temp, False, False, 0)
        wx_card.pack_start(self.wx_desc, False, False, 0)
        wx_card.pack_start(self.wx_city, False, False, 0)
        top_row.pack_start(clickable(wx_card, lambda: app.switch_page("weather")), False, False, 0)

        # Card rápido do Sistema + Grafo
        pc_card = card("card-clickable", spacing=4)
        pc_card.set_size_request(155, -1)
        pc_head = Gtk.Box(spacing=6)
        pc_head.pack_start(icon("\uf108", "accent"), False, False, 0)
        pc_head.pack_start(label("SISTEMA", "card-title"), False, False, 0)
        pc_card.pack_start(pc_head, False, False, 0)
        self.pc_cpu = label("CPU --%", "card-value")
        self.pc_ram = label("RAM --%", "card-text")
        self.pc_graph = label("", "muted")
        pc_card.pack_start(self.pc_cpu, False, False, 0)
        pc_card.pack_start(self.pc_ram, False, False, 0)
        pc_card.pack_start(self.pc_graph, False, False, 0)
        top_row.pack_start(clickable(pc_card, lambda: app.switch_page("pc")), False, False, 0)

        # --- LINHA 2: Agenda/Tarefas + Player de Música ---
        mid_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self.pack_start(mid_row, True, True, 0)

        # Card Agenda & Tarefas
        ag_card = card(spacing=6)
        ag_head = Gtk.Box(spacing=6)
        ag_head.pack_start(icon("\uf073", "accent"), False, False, 0)
        ag_head.pack_start(label("AGENDA & TAREFAS", "card-title"), False, False, 0)
        open_ag = Gtk.Button(label="abrir")
        open_ag.get_style_context().add_class("ghost-btn")
        open_ag.connect("clicked", lambda _b: app.switch_page("agenda"))
        ag_head.pack_end(open_ag, False, False, 0)
        ag_card.pack_start(ag_head, False, False, 0)

        quick_row = Gtk.Box(spacing=6)
        self.quick_task_entry = Gtk.Entry()
        self.quick_task_entry.set_placeholder_text("Nova tarefa rápida + Enter…")
        self.quick_task_entry.get_style_context().add_class("cleo-chat-input")
        self.quick_task_entry.connect("activate", lambda _e: self._add_quick_task())
        quick_row.pack_start(self.quick_task_entry, True, True, 0)
        ag_card.pack_start(quick_row, False, False, 0)

        ag_scroll = Gtk.ScrolledWindow()
        ag_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        ag_scroll.get_style_context().add_class("cleo-scroll")
        self.ag_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        ag_scroll.add(self.ag_list)
        ag_card.pack_start(ag_scroll, True, True, 0)
        mid_row.pack_start(ag_card, True, True, 0)

        # Card Tocando Agora (Mini Player)
        mp_card = card(spacing=8)
        mp_card.set_size_request(250, -1)
        mp_head = Gtk.Box(spacing=6)
        mp_head.pack_start(icon("\uf001", "accent"), False, False, 0)
        mp_head.pack_start(label("TOCANDO AGORA", "card-title"), False, False, 0)
        open_mp = Gtk.Button(label="player")
        open_mp.get_style_context().add_class("ghost-btn")
        open_mp.connect("clicked", lambda _b: app.switch_page("music"))
        mp_head.pack_end(open_mp, False, False, 0)
        mp_card.pack_start(mp_head, False, False, 0)

        mp_body = Gtk.Box(spacing=10)
        mp_body.set_valign(Gtk.Align.CENTER)
        self.mp_art = AlbumArt(64, radius=10.0)
        mp_body.pack_start(self.mp_art, False, False, 0)
        mp_info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        mp_info.set_valign(Gtk.Align.CENTER)
        self.mp_title = label("Nada tocando", "card-text", ellipsize=True, max_chars=20)
        self.mp_artist = label("Abra seu player favorito", "muted", ellipsize=True, max_chars=22)
        mp_info.pack_start(self.mp_title, False, False, 0)
        mp_info.pack_start(self.mp_artist, False, False, 0)
        mp_body.pack_start(mp_info, True, True, 0)
        mp_card.pack_start(mp_body, True, True, 0)

        mp_ctrls = Gtk.Box(spacing=10)
        mp_ctrls.set_halign(Gtk.Align.CENTER)
        b_prev, _ = media_button("\uf048", "media-btn-sm")
        b_play, self.mp_play_ic = media_button("\uf04b", "media-btn-main", "media-btn-sm")
        b_next, _ = media_button("\uf051", "media-btn-sm")
        b_prev.connect("clicked", lambda _b: run_async(app.media.previous, lambda _r: app.poll_media_now(250)))
        b_play.connect("clicked", lambda _b: run_async(app.media.play_pause, lambda _r: app.poll_media_now(250)))
        b_next.connect("clicked", lambda _b: run_async(app.media.next, lambda _r: app.poll_media_now(250)))
        for b in (b_prev, b_play, b_next):
            mp_ctrls.pack_start(b, False, False, 0)
        mp_card.pack_start(mp_ctrls, False, False, 2)
        mid_row.pack_start(mp_card, False, False, 0)

        self.refresh_brain_summary()

    def get_subtitle(self) -> str:
        kg = self.app.brain.llm.graph
        return f"Painel geral  ·  {len(kg.nodes)} memórias no grafo  ·  clique ou esfregue na Alicia para interagir"

    def on_show(self) -> None:
        super().on_show()
        self.refresh_brain_summary()
        self.reload_cards()

    def tick(self, dt: float, frame: int) -> None:
        self.hero_avatar.queue_draw()
        if frame % 90 == 0:
            run_async(system_snapshot, self._on_sys)

    def refresh_brain_summary(self) -> None:
        b = self.app.brain
        kg = b.llm.graph
        dop = int(b.dopamine_level * 100)
        estilo = b.INTENT_LABELS[b.last_chosen_idx]
        self.mood_lbl.set_text(f"modo {estilo} · dopamina {dop}%")
        self.pc_graph.set_text(f"{len(kg.nodes)} nós · {len(kg.edges)} relações")

    def reload_cards(self) -> None:
        run_async(weather_snapshot, self._on_wx)
        run_async(system_snapshot, self._on_sys)
        run_async(lambda: build_daily_briefing(self.app.agenda, self.app.brain.llm.episodic), self._on_briefing)
        self._load_agenda_preview()

    def _on_briefing(self, data: dict[str, Any] | None) -> None:
        if not data:
            return
        self._last_briefing_prompt = data.get("prompt_for_chat", "")
        self.briefing_lbl.set_text(data.get("summary", ""))

    def _open_briefing_in_chat(self) -> None:
        prompt = getattr(self, "_last_briefing_prompt", "") or (
            "Me dê um briefing rápido de hoje com base na minha agenda, tarefas e notas."
        )
        self.app.chat_entry.set_text(prompt)
        self.app._on_send_message()

    def update_focus_label(self, remaining_secs: int) -> None:
        if remaining_secs <= 0:
            self.btn_focus.set_label("foco 25m")
            self.btn_focus.get_style_context().remove_class("popup-btn-confirm")
            self.btn_focus.get_style_context().add_class("ghost-btn")
        else:
            mm, ss = divmod(remaining_secs, 60)
            self.btn_focus.set_label(f"⏱ {mm:02d}:{ss:02d}")
            self.btn_focus.get_style_context().remove_class("ghost-btn")
            self.btn_focus.get_style_context().add_class("popup-btn-confirm")

    def _on_wx(self, data: dict[str, Any] | None) -> None:
        if not data:
            return
        self.wx_icon.set_text(data["icon"])
        self.wx_temp.set_text(f"{round(data['temp'])}°C")
        self.wx_desc.set_text(data["desc"].capitalize())
        self.wx_city.set_text(data["city"])

    def _on_sys(self, snap: dict[str, Any] | None) -> None:
        if not snap:
            return
        self.pc_cpu.set_text(f"CPU {snap['cpu']:.0f}%")
        self.pc_ram.set_text(f"RAM {snap['ram_pct']:.0f}% ({snap['ram_used_gb']:.1f}G)")
        kg = self.app.brain.llm.graph
        self.pc_graph.set_text(f"🕸 {len(kg.nodes)} memórias")

    def _load_agenda_preview(self) -> None:
        ag = self.app.agenda
        today = date.today()

        def _fetch() -> list[dict[str, Any]]:
            return [i for i in ag.combined(today, today + timedelta(days=5)) if not i.get("done")][:5]

        def _done(items: list[dict[str, Any]] | None) -> None:
            clear_box(self.ag_list)
            if not items:
                self.ag_list.pack_start(label("Nenhum compromisso ou tarefa pendente.", "muted"), False, False, 6)
            else:
                for it in items:
                    r = Gtk.Box(spacing=8)
                    r.get_style_context().add_class("agenda-row")
                    when = day_label(it["date"]) if it["date"] else "Tarefa"
                    if it.get("start"):
                        when += f" {it['start']}"
                    w_lbl = label(when, "agenda-time")
                    w_lbl.set_width_chars(12)
                    r.pack_start(w_lbl, False, False, 0)
                    r.pack_start(label(it["title"], "agenda-title", ellipsize=True), True, True, 0)
                    self.ag_list.pack_start(r, False, False, 0)
            self.ag_list.show_all()

        run_async(_fetch, _done)

    def _add_quick_task(self) -> None:
        txt = self.quick_task_entry.get_text().strip()
        if not txt:
            return
        self.quick_task_entry.set_text("")
        self.app.agenda.add_from_text(txt)
        self.app.refresh_badges()
        self._load_agenda_preview()

    def update_media_preview(self, state: dict[str, Any] | None, art_path: str | None) -> None:
        if not state:
            self.mp_title.set_text("Nada tocando")
            self.mp_artist.set_text("Abra o Spotify ou navegador")
            self.mp_play_ic.set_text("\uf04b")
            self.mp_art.set_path(None)
            return
        self.mp_title.set_text(state["title"])
        self.mp_artist.set_text(state["artist"] or state["player"])
        self.mp_play_ic.set_text("\uf04c" if state["status"] == "Playing" else "\uf04b")
        self.mp_art.set_path(art_path)
