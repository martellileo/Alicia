"""
Interface Principal da Alicia (Wayland Layer-Shell) — Painel Horizontal v2.

Três estados na mesma janela Layer-Shell:
1. Pílula recolhida (78x26px) no canto superior esquerdo — abre ao CLICAR.
2. Pop-up compacto de confirmação de ação (285x98px).
3. Painel horizontal expandido (820x500px) — fecha no botão ✕ (ou tecla Esc):
   - Sidebar esquerda (mini-Alicia animada, barra de dopamina, navegação com badges,
     mini "tocando agora" e modo compacto).
   - Área principal à direita com cabeçalho, Stack de páginas (Início, Conversa,
     Agenda, Música, Memória, Mente, Clima, Meu PC, Ajustes) e barra de chat fixa.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
import random
import subprocess
import threading
import time
from typing import TYPE_CHECKING, Any

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("Pango", "1.0")
gi.require_version("GtkLayerShell", "0.1")
from gi.repository import Gdk, GLib, Gtk, GtkLayerShell, Pango  # noqa: E402

from alicia.agent_bridge import AgentBridge  # noqa: E402
from alicia.services.vision import capture_screen, wants_screen_vision  # noqa: E402
from alicia.services.agenda import AgendaService  # noqa: E402
from alicia.services.media import MediaService  # noqa: E402
from alicia.services.routine import RoutineTracker, get_active_window, is_coding_or_study_window  # noqa: E402
from alicia.services.system import system_snapshot  # noqa: E402
from alicia.ui.character import AliciaCharacter, draw_status_dots  # noqa: E402
from alicia.ui.pages.agenda import AgendaPage  # noqa: E402
from alicia.ui.pages.base import Page, icon, label, run_async  # noqa: E402
from alicia.ui.pages.chat import ChatPage  # noqa: E402
from alicia.ui.pages.home import HomePage  # noqa: E402
from alicia.ui.pages.memory import MemoryPage  # noqa: E402
from alicia.ui.pages.mind import MindPage  # noqa: E402
from alicia.ui.pages.music import MusicPage  # noqa: E402
from alicia.ui.pages.notes import NotesPage  # noqa: E402
from alicia.ui.pages.pc import PcPage  # noqa: E402
from alicia.ui.pages.settings import SettingsPage  # noqa: E402
from alicia.ui.pages.weather import WeatherPage  # noqa: E402
from alicia.ui.sidebar import Sidebar  # noqa: E402
from alicia.ui.styles import CSS_STYLES  # noqa: E402

if TYPE_CHECKING:
    from alicia.brain import ArtificialBrain


class AliciaOverlayBar(Gtk.Window):
    COLLAPSED_W = 78
    COLLAPSED_H = 26
    POPUP_W = 285
    POPUP_H = 98
    EXPANDED_W = 1354
    EXPANDED_H = 520

    MARGIN_LEFT = 6
    MARGIN_TOP = 4
    FRAME_MS = 33  # ~30 fps

    USER_NAME = "Léo"

    GREETING_FOLLOWUPS: dict[str, tuple[str, ...]] = {
        "madrugada": (
            "Ainda acordado? Tô aqui se precisar de algo.",
            "Madrugada produtiva? Me chama se precisar.",
        ),
        "manhã": (
            "Pronta pra começar o dia com você. No que vamos trabalhar?",
            "Café tomado? Tô por aqui pro que precisar.",
            "Que o dia renda! Me chama quando quiser.",
        ),
        "tarde": (
            "Como está indo o dia? Tô por aqui pro que precisar.",
            "Bora continuar? Me chama quando quiser.",
            "Se precisar de uma ajuda, é só falar.",
        ),
        "noite": (
            "Como foi o dia? Tô por aqui se precisar de algo.",
            "Fechando o dia? Me chama se precisar.",
            "Tô por aqui pro que precisar.",
        ),
    }

    def __init__(self, brain: ArtificialBrain) -> None:
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self.brain = brain
        self.character = AliciaCharacter()
        self.media = MediaService()
        self.agenda = AgendaService()
        self.routine = RoutineTracker()
        self._notified_ctx_tasks: set[str] = set()

        self.is_expanded = False
        self.is_popup_active = False
        self.current_page_name = "home"
        self.pending_action: dict[str, Any] | None = None
        self.last_media_state: dict[str, Any] | None = None
        self._media_polling = False
        self.focus_until: float = 0.0

        self._last_frame = time.monotonic()
        self._frame_count = 0
        self._periodic_count = 0

        self._apply_css()
        self._init_layer_shell()
        self._build_ui()

        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK)
        self.connect("button-press-event", self._on_window_press)
        self.connect("key-press-event", self._on_key_press)

        GLib.timeout_add(self.FRAME_MS, self._animate)
        GLib.timeout_add(1500, self._periodic_tasks)

        self.agent_bridge = AgentBridge(
            on_action_event=lambda ev: GLib.idle_add(self._on_external_agent_event, ev)
        )

        self.chat_page.add_bubble(self._startup_greeting(), is_user=False, allow_feedback=False)
        self.poll_media_now()

    # ---------------- saudações ----------------

    def _period_salutation(self) -> tuple[str, str]:
        hour = datetime.now().hour
        if hour < 5:
            return "Boa noite", "madrugada"
        if hour < 12:
            return "Bom dia", "manhã"
        if hour < 18:
            return "Boa tarde", "tarde"
        return "Boa noite", "noite"

    def startup_greeting_title(self) -> str:
        salutation, _ = self._period_salutation()
        return f"{salutation}, {self.USER_NAME}!"

    def startup_greeting_sub(self) -> str:
        _, period = self._period_salutation()
        return random.choice(self.GREETING_FOLLOWUPS[period])

    def _startup_greeting(self) -> str:
        return f"{self.startup_greeting_title()} {self.startup_greeting_sub()}"

    # ---------------- configuração da janela ----------------

    def _apply_css(self) -> None:
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS_STYLES)
        screen = Gdk.Screen.get_default()
        if screen is not None:
            Gtk.StyleContext.add_provider_for_screen(
                screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )
        self.set_name("cleo-layer-window")
        self.set_app_paintable(True)
        screen = self.get_screen()
        if screen is not None:
            visual = screen.get_rgba_visual()
            if visual is not None:
                self.set_visual(visual)

    def _init_layer_shell(self) -> None:
        GtkLayerShell.init_for_window(self)
        GtkLayerShell.set_namespace(self, "cleo-bar")
        GtkLayerShell.set_layer(self, GtkLayerShell.Layer.TOP)
        GtkLayerShell.set_exclusive_zone(self, -1)

        GtkLayerShell.set_anchor(self, GtkLayerShell.Edge.TOP, True)
        GtkLayerShell.set_anchor(self, GtkLayerShell.Edge.LEFT, True)
        GtkLayerShell.set_margin(self, GtkLayerShell.Edge.TOP, self.MARGIN_TOP)
        GtkLayerShell.set_margin(self, GtkLayerShell.Edge.LEFT, self.MARGIN_LEFT)

        GtkLayerShell.set_keyboard_mode(self, GtkLayerShell.KeyboardMode.NONE)

        self.set_decorated(False)
        self.set_resizable(False)
        self.set_size_request(self.COLLAPSED_W, self.COLLAPSED_H)

    # ---------------- construção da UI ----------------

    def _build_ui(self) -> None:
        self.root_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.root_box.get_style_context().add_class("cleo-pill-collapsed")
        self.add(self.root_box)

        # --- 1. MODO RECOLHIDO: pílula clicável ---
        self.collapsed_box = Gtk.EventBox()
        self.collapsed_box.set_visible_window(True)
        self.collapsed_box.set_above_child(True)
        self.collapsed_box.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK)
        self.collapsed_box.connect("button-press-event", self._on_pill_clicked)

        self.pill_area = Gtk.DrawingArea()
        self.pill_area.set_size_request(self.COLLAPSED_W - 2, self.COLLAPSED_H - 2)
        self.pill_area.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK)
        self.pill_area.connect("button-press-event", self._on_pill_clicked)
        self.pill_area.connect("draw", self._draw_pill)
        self.collapsed_box.add(self.pill_area)
        self.root_box.pack_start(self.collapsed_box, True, True, 0)

        # --- 2. MODO POP-UP DE AÇÃO ---
        self.popup_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.popup_box.set_no_show_all(True)

        self.popup_avatar = Gtk.DrawingArea()
        self.popup_avatar.set_size_request(52, -1)
        self.popup_avatar.connect("draw", self._draw_popup_avatar)
        self.popup_box.pack_start(self.popup_avatar, False, False, 0)

        popup_content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.popup_title_lbl = Gtk.Label(label="[Agente] Confirmação")
        self.popup_title_lbl.set_xalign(0.0)
        self.popup_title_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        self.popup_title_lbl.get_style_context().add_class("popup-title")
        popup_content.pack_start(self.popup_title_lbl, False, False, 0)

        self.popup_desc_lbl = Gtk.Label(label="")
        self.popup_desc_lbl.set_xalign(0.0)
        self.popup_desc_lbl.set_line_wrap(True)
        self.popup_desc_lbl.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        self.popup_desc_lbl.set_lines(2)
        self.popup_desc_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        self.popup_desc_lbl.set_max_width_chars(28)
        self.popup_desc_lbl.get_style_context().add_class("popup-desc")
        popup_content.pack_start(self.popup_desc_lbl, True, True, 0)

        popup_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.popup_confirm_btn = Gtk.Button(label="confirmar")
        self.popup_confirm_btn.get_style_context().add_class("popup-btn-confirm")
        self.popup_confirm_btn.connect("clicked", lambda _b: self.confirm_pending_action())
        popup_btns.pack_start(self.popup_confirm_btn, True, True, 0)

        self.popup_dismiss_btn = Gtk.Button(label="dispensar")
        self.popup_dismiss_btn.get_style_context().add_class("popup-btn-dismiss")
        self.popup_dismiss_btn.connect("clicked", lambda _b: self.dismiss_pending_action())
        popup_btns.pack_start(self.popup_dismiss_btn, False, False, 0)

        popup_content.pack_start(popup_btns, False, False, 0)
        self.popup_box.pack_start(popup_content, True, True, 0)
        self.root_box.pack_start(self.popup_box, True, True, 0)

        # --- 3. MODO EXPANDIDO HORIZONTAL ---
        self.expanded_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.expanded_box.set_no_show_all(True)

        # Instancia páginas
        self.home_page = HomePage(self)
        self.chat_page = ChatPage(self)
        self.agenda_page = AgendaPage(self)
        self.notes_page = NotesPage(self)
        self.music_page = MusicPage(self)
        self.memory_page = MemoryPage(self)
        self.mind_page = MindPage(self)
        self.weather_page = WeatherPage(self)
        self.pc_page = PcPage(self)
        self.settings_page = SettingsPage(self)

        page_list: list[Page] = [
            self.home_page,
            self.chat_page,
            self.agenda_page,
            self.notes_page,
            self.music_page,
            self.memory_page,
            self.mind_page,
            self.weather_page,
            self.pc_page,
            self.settings_page,
        ]
        self.pages: dict[str, Page] = {p.name: p for p in page_list}

        # Sidebar à esquerda
        self.sidebar = Sidebar(self, page_list)
        self.expanded_box.pack_start(self.sidebar, False, False, 0)

        # Coluna principal à direita
        content_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        content_col.get_style_context().add_class("content-area")
        self.expanded_box.pack_start(content_col, True, True, 0)

        # Header do conteúdo: título + subtítulo + recolher sidebar + botão X
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        title_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        self.header_title = label("Início", "page-title")
        self.header_sub = label("", "page-subtitle", ellipsize=True)
        title_col.pack_start(self.header_title, False, False, 0)
        title_col.pack_start(self.header_sub, False, False, 0)
        header.pack_start(title_col, True, True, 0)

        btn_collapse_sb = Gtk.Button()
        btn_collapse_sb.add(icon("\uf0c9"))
        btn_collapse_sb.set_tooltip_text("Recolher/expandir barra lateral")
        btn_collapse_sb.get_style_context().add_class("icon-btn")
        btn_collapse_sb.set_valign(Gtk.Align.START)
        btn_collapse_sb.connect("clicked", lambda _b: self.sidebar.toggle_compact())
        header.pack_start(btn_collapse_sb, False, False, 0)

        btn_close = Gtk.Button()
        btn_close.add(icon("\uf00d"))
        btn_close.set_tooltip_text("Fechar painel (Esc)")
        btn_close.get_style_context().add_class("icon-btn")
        btn_close.get_style_context().add_class("close-btn")
        btn_close.set_valign(Gtk.Align.START)
        btn_close.connect("clicked", lambda _b: self.collapse_bar())
        header.pack_start(btn_close, False, False, 0)

        content_col.pack_start(header, False, False, 0)

        # Banner global de confirmação de ação (visível em qualquer aba quando houver ação pendente)
        self.global_action_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.global_action_bar.get_style_context().add_class("card")
        self.global_action_bar.set_no_show_all(True)
        self.global_action_lbl = label("", "popup-title", wrap=True, ellipsize=True)
        self.global_action_bar.pack_start(self.global_action_lbl, True, True, 0)
        g_ok = Gtk.Button(label="confirmar")
        g_ok.get_style_context().add_class("popup-btn-confirm")
        g_ok.connect("clicked", lambda _b: self.confirm_pending_action())
        g_no = Gtk.Button(label="dispensar")
        g_no.get_style_context().add_class("popup-btn-dismiss")
        g_no.connect("clicked", lambda _b: self.dismiss_pending_action())
        self.global_action_bar.pack_end(g_no, False, False, 0)
        self.global_action_bar.pack_end(g_ok, False, False, 0)
        content_col.pack_start(self.global_action_bar, False, False, 0)

        # Stack de páginas (isolado em ScrolledWindow para travar o tamanho da janela)
        self.stack = Gtk.Stack()
        self.stack.set_homogeneous(False)
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(150)
        for p in page_list:
            self.stack.add_named(p, p.name)
        stack_scroll = Gtk.ScrolledWindow()
        stack_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        stack_scroll.set_propagate_natural_width(False)
        stack_scroll.set_propagate_natural_height(False)
        stack_scroll.get_style_context().add_class("cleo-scroll")
        stack_scroll.add(self.stack)
        content_col.pack_start(stack_scroll, True, True, 0)

        # Barra de mensagem fixa no rodapé (disponível em todas as telas)
        chat_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.chat_entry = Gtk.Entry()
        self.chat_entry.set_placeholder_text("Fale com a Alicia de qualquer tela…")
        self.chat_entry.get_style_context().add_class("cleo-chat-input")
        self.chat_entry.connect("activate", self._on_send_message)
        chat_bar.pack_start(self.chat_entry, True, True, 0)

        vision_btn = Gtk.Button()
        vision_btn.add(icon("\uf030"))
        vision_btn.set_tooltip_text("Olhar minha tela (Visão Gemini)")
        vision_btn.get_style_context().add_class("ghost-btn")
        vision_btn.connect("clicked", lambda _b: self._on_vision_clicked())
        chat_bar.pack_start(vision_btn, False, False, 0)

        send_btn = Gtk.Button()
        send_btn.add(icon("\uf1d8"))
        send_btn.set_tooltip_text("Enviar mensagem")
        send_btn.get_style_context().add_class("send-btn")
        send_btn.connect("clicked", self._on_send_message)
        chat_bar.pack_start(send_btn, False, False, 0)
        content_col.pack_start(chat_bar, False, False, 0)

        self.root_box.pack_start(self.expanded_box, True, True, 0)
        self.refresh_badges()

    # ---------------- navegação entre páginas ----------------

    def switch_page(self, name: str) -> None:
        if name not in self.pages:
            return
        prev = self.pages.get(self.current_page_name)
        if prev is not None:
            prev.on_hide()
        self.current_page_name = name
        page = self.pages[name]
        self.stack.set_visible_child_name(name)
        self.sidebar.set_active(name)
        self.header_title.set_text(page.title)
        self.header_sub.set_text(page.get_subtitle())
        page.on_show()

    def refresh_badges(self) -> None:
        self.sidebar.update_badges(self.pages)
        cur = self.pages.get(self.current_page_name)
        if cur is not None:
            self.header_sub.set_text(cur.get_subtitle())

    # ---------------- estímulos na Alicia (cuddle / bonk) ----------------

    def apply_stimulus(self, reward: float, anim: str, at_x: float = 0.0) -> None:
        self.brain.apply_stimulus(reward)
        self.brain.register_interaction_stimulus(anim)
        self.character.angry = self.brain.is_angry
        self.character.trigger(anim, at_x=at_x)
        self.sidebar.update_brain()
        self.home_page.refresh_brain_summary()
        self.mind_page.refresh()

    # ---------------- loop de animação e tarefas periódicas ----------------

    def _animate(self) -> bool:
        now = time.monotonic()
        dt = now - self._last_frame
        self._last_frame = now
        self._frame_count += 1
        now_angry = self.brain.is_angry
        if self.character.angry != now_angry:
            self.character.angry = now_angry
            self.character._request_eyes()
            self.home_page.refresh_brain_summary()
            self.mind_page.refresh()
        self.character.update(dt)

        if self.is_expanded:
            if self.character.is_busy() or self._frame_count % 2 == 0:
                self.sidebar.tick()
            cur = self.pages.get(self.current_page_name)
            if cur is not None:
                cur.tick(dt, self._frame_count)
        elif self.is_popup_active:
            if self.character.is_busy() or self._frame_count % 2 == 0:
                self.popup_avatar.queue_draw()
        elif self.character.is_busy() or self._frame_count % 2 == 0:
            self.pill_area.queue_draw()
        return True

    def _periodic_tasks(self) -> bool:
        self._periodic_count += 1
        if self.is_expanded:
            self.poll_media_now()
        for task in self.agenda.due_reminders():
            AgendaService.notify("Lembrete da Alicia", task.title)
            self.chat_page.add_bubble(f"🔔 Lembrete: {task.title}", is_user=False)

        if self.focus_until > 0.0:
            rem = self.focus_until - time.monotonic()
            if rem <= 0.0:
                self.focus_until = 0.0
                self.character.focus_mode = False
                run_async(
                    lambda: subprocess.run(["noctalia", "msg", "notification-dnd-toggle"], capture_output=True, timeout=2.0),
                    lambda _r: None,
                )
                AgendaService.notify("Sessão de Foco concluída!", "25 minutos completos. Hora de uma pausa rápida!")
                self.chat_page.add_bubble("⏱️ Sessão de foco de 25 min concluída! DND desativado — quer fazer uma pausa?", is_user=False)
                self.home_page.update_focus_label(0)
            else:
                self.home_page.update_focus_label(int(rem))

        # A cada ~30s verifica janela ativa (modo foco visual + rotina + agenda contextual + temp CPU)
        if self._periodic_count % 20 == 1:
            def _check_ctx() -> tuple[bool, str | None, str]:
                cls, title = get_active_window()
                coding = is_coding_or_study_window(cls, title)
                snap = system_snapshot()
                temp = float(snap.get("cpu_temp") or 0.0)
                thermal = "hot" if temp >= 72.0 else ("cold" if 0.0 < temp <= 45.0 else "normal")
                tip: str | None = None
                if coding:
                    self.routine.record("coding")
                    today = date.today()
                    for item in self.agenda.combined(today, today + timedelta(days=1)):
                        if item.get("done"):
                            continue
                        t_low = str(item.get("title") or "").lower()
                        if any(k in t_low for k in ("tcc", "prova", "seminario", "seminário", "trabalho", "entrega")):
                            key = f"{item.get('date')}:{t_low}"
                            if key not in self._notified_ctx_tasks:
                                self._notified_ctx_tasks.add(key)
                                tip = f"💡 Vi que você abriu o editor/estudo — lembrete de prazo próximo: **{item['title']}** ({item.get('date')})."
                                break
                return coding, tip, thermal

            def _on_ctx(res: tuple[bool, str | None, str] | None) -> None:
                if res is None:
                    return
                coding, tip, thermal = res
                self.character.focus_mode = (self.focus_until > 0.0) or coding
                if time.monotonic() >= self.character.thermal_override_until:
                    self.character.thermal_state = thermal
                if tip:
                    self.chat_page.add_bubble(tip, is_user=False, allow_feedback=False)

            run_async(_check_ctx, _on_ctx)

        # A cada ~45s verifica eventos do Google Calendar nos próximos 15 min
        if self._periodic_count % 30 == 1:
            def _check_cal() -> list[dict[str, Any]]:
                return self.agenda.upcoming_google_alerts(minutes_ahead=15)

            def _on_alerts(alerts: list[dict[str, Any]] | None) -> None:
                for al in alerts or []:
                    msg = f"{al['title']} começa às {al['start']} (em {al['minutes']} min)"
                    AgendaService.notify("Próximo compromisso", msg)
                    self.chat_page.add_bubble(f"📅 Lembrete proativo: {msg}", is_user=False)

            run_async(_check_cal, _on_alerts)
        return True

    def toggle_focus_mode(self, minutes: int = 25) -> None:
        if self.focus_until > 0.0:
            self.focus_until = 0.0
            self.character.focus_mode = False
            self.home_page.update_focus_label(0)
            run_async(
                lambda: subprocess.run(["noctalia", "msg", "notification-dnd-toggle"], capture_output=True, timeout=2.0),
                lambda _r: None,
            )
        else:
            self.focus_until = time.monotonic() + minutes * 60.0
            self.character.focus_mode = True
            self.home_page.update_focus_label(minutes * 60)

            def _start_focus_env() -> None:
                try:
                    subprocess.run(["noctalia", "msg", "notification-dnd-toggle"], capture_output=True, timeout=2.0)
                except Exception:
                    pass
                try:
                    st = self.media.get_state()
                    if (not st or st.get("status") != "Playing") and self.media.list_players():
                        self.media.play_pause()
                except Exception:
                    pass

            run_async(_start_focus_env, lambda _r: self.poll_media_now(400))

    def poll_media_now(self, delay_ms: int = 0) -> None:
        def _trigger() -> bool:
            if self._media_polling:
                return False
            self._media_polling = True

            def _fetch() -> tuple[dict[str, Any] | None, str | None, list[str]]:
                st = self.media.get_state()
                art = self.media.resolve_art(st["art_url"]) if st and st.get("art_url") else None
                players = self.media.list_players() if self.current_page_name == "music" else []
                return st, art, players

            def _done(res: tuple[dict[str, Any] | None, str | None, list[str]] | None) -> None:
                self._media_polling = False
                if res is None:
                    return
                st, art, players = res
                self.last_media_state = st
                playing = bool(st and st.get("status") == "Playing")
                self.character.listening_music = playing
                if playing:
                    self.routine.record("music")
                self.sidebar.update_now_playing(st)
                self.music_page.update_state(st, art, players)
                self.home_page.update_media_preview(st, art)
                if self.current_page_name == "music":
                    self.header_sub.set_text(self.music_page.get_subtitle())

            run_async(_fetch, _done)
            return False

        if delay_ms > 0:
            GLib.timeout_add(delay_ms, _trigger)
        else:
            _trigger()

    # ---------------- envio e recepção de mensagens ----------------

    def _on_vision_clicked(self) -> None:
        prompt = self.chat_entry.get_text().strip() or "O que está na minha tela agora? Se houver algum erro ou código, explique como resolver."
        self.chat_entry.set_text("")
        self._start_screen_vision(prompt)

    def _start_screen_vision(self, prompt_text: str) -> None:
        if self.current_page_name != "chat":
            self.switch_page("chat")
        self.chat_page.add_bubble(f"📷 {prompt_text}", is_user=True)
        self.character.set_thinking(True)
        self.header_sub.set_text("Capturando e analisando a tela…")

        # Oculta a janela brevemente para não tampar o que está atrás na captura
        self.hide()

        def _capture_and_run() -> bool:
            shot = capture_screen()
            self.show()

            if not shot:
                self._on_reply_ready({"reply": "Não consegui capturar a tela (verifique se o 'grim' está disponível)."})
                return False

            img_bytes, mime = shot

            def _worker() -> None:
                reply = self.brain.llm.analyze_screen(self.brain, prompt_text, img_bytes, mime)
                GLib.idle_add(self._on_reply_ready, {"reply": reply})

            threading.Thread(target=_worker, daemon=True).start()
            return False

        GLib.timeout_add(180, _capture_and_run)

    def _on_send_message(self, *_a: object) -> None:
        text = self.chat_entry.get_text().strip()
        if not text:
            return
        self.chat_entry.set_text("")
        if wants_screen_vision(text):
            self._start_screen_vision(text)
            return
        if self.current_page_name != "chat":
            self.switch_page("chat")
        self.chat_page.add_bubble(text, is_user=True)
        self.character.set_thinking(True)
        self.header_sub.set_text(self.chat_page.get_subtitle())

        def _worker() -> None:
            result = self.brain.generate_reply(text)
            GLib.idle_add(self._on_reply_ready, result)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_reply_ready(self, result: dict[str, Any]) -> bool:
        clean_reply = result["reply"].replace("**", "").replace("*", "")
        self.chat_page.add_bubble(clean_reply, is_user=False)
        self.character.set_thinking(False)

        imp = result.get("implicit_feedback")
        if imp:
            self.character.trigger("cuddle" if imp["reward"] > 0 else "bonk")

        self.sidebar.update_brain()
        self.mind_page.refresh()
        self.memory_page.refresh()
        self.notes_page.refresh()
        self.agenda_page.external_change()
        self.home_page.refresh_brain_summary()
        self.refresh_badges()
        self.poll_media_now(400)

        # Extração autônoma de fatos em background (sem travar a UI)
        def _on_auto_facts(_added: int) -> bool:
            self.memory_page.refresh()
            self.home_page.refresh_brain_summary()
            self.refresh_badges()
            return False

        self.brain.llm.extract_facts_async(
            self.brain.last_user_text,
            on_done=lambda n: GLib.idle_add(_on_auto_facts, n),
        )

        if result.get("pending_action"):
            self._on_external_agent_event(result["pending_action"])
        return False

    # ---------------- pop-up de ações de agentes ----------------

    def _on_external_agent_event(self, event: dict[str, Any]) -> bool:
        self.pending_action = event
        src = event.get("source", "Agente")
        title = event.get("title", "Confirmação")
        desc = event.get("description", "")

        self.popup_title_lbl.set_text(f"{src} · {title}")
        self.popup_desc_lbl.set_text(desc)
        self.global_action_lbl.set_text(f"{src} · {title}: {desc}")
        self.chat_page.show_action(f"{src} · {title}: {desc}")
        self.character.set_alert(True)

        if self.is_expanded:
            self.global_action_bar.set_no_show_all(False)
            self.global_action_bar.show_all()
        else:
            self.is_popup_active = True
            ctx = self.root_box.get_style_context()
            ctx.remove_class("cleo-pill-collapsed")
            ctx.add_class("cleo-popup-alert")

            self.collapsed_box.hide()
            self.popup_box.set_no_show_all(False)
            self.popup_box.show_all()

            self.set_size_request(self.POPUP_W, self.POPUP_H)
            self.resize(self.POPUP_W, self.POPUP_H)
        return False

    def confirm_pending_action(self) -> None:
        if not self.pending_action:
            return
        action = self.pending_action
        self.pending_action = None
        self.is_popup_active = False
        self.character.set_alert(False)
        self.global_action_bar.hide()
        self.chat_page.hide_action()

        if not self.is_expanded:
            self._restore_collapsed_pill()

        # Alertas externos (ex.: Antigravity) apenas fecham o pop-up sem focar janela nem sujar o chat
        if action.get("action_type") in ("focus_window", "acknowledge"):
            return

        def _done(feedback: str | None) -> None:
            msg = feedback or "Ação executada."
            self.chat_page.add_bubble(f"✓ {msg}", is_user=False)
            self.brain.llm.chat_history.append({"role": "assistant", "content": msg})
            self.brain.llm._save_history()

        run_async(lambda: AgentBridge.execute_confirmed_action(action), _done)

    def dismiss_pending_action(self) -> None:
        self.pending_action = None
        self.is_popup_active = False
        self.character.set_alert(False)
        self.global_action_bar.hide()
        self.chat_page.hide_action()
        if not self.is_expanded:
            self._restore_collapsed_pill()

    def _restore_collapsed_pill(self) -> None:
        self.popup_box.hide()
        self.expanded_box.hide()
        self.collapsed_box.show_all()

        ctx = self.root_box.get_style_context()
        ctx.remove_class("cleo-panel-expanded")
        ctx.remove_class("cleo-popup-alert")
        ctx.add_class("cleo-pill-collapsed")

        self.set_size_request(self.COLLAPSED_W, self.COLLAPSED_H)
        self.resize(self.COLLAPSED_W, self.COLLAPSED_H)

    # ---------------- desenho da pílula e pop-up ----------------

    def _draw_pill(self, widget: Gtk.DrawingArea, cr: cairo.Context) -> bool:
        h = float(widget.get_allocated_height())
        self.character.render(cr, 5.0, 2.0, 34.0, h - 4.0, compact=True, show_badge=False)
        ch = self.character
        neutral = (0.80, 0.84, 0.92)
        color = tuple(n + (a - n) * ch.tint for n, a in zip(neutral, ch.accent))
        draw_status_dots(cr, 56.0, h / 2.0, 6.0, 1.7, ch.t, ch.think_mix, color)  # type: ignore[arg-type]
        return False

    def _draw_popup_avatar(self, widget: Gtk.DrawingArea, cr: cairo.Context) -> bool:
        w = float(widget.get_allocated_width())
        h = float(widget.get_allocated_height())
        self.character.render(cr, 2.0, h * 0.18, w - 2.0, h * 0.6, compact=True)
        return False

    # ---------------- abrir com clique / fechar no X ----------------

    def _on_window_press(self, _widget: Gtk.Widget, event: Gdk.EventButton) -> bool:
        if event.button == 1 and not self.is_expanded and not self.is_popup_active:
            self.expand_bar()
            return True
        return False

    def _on_pill_clicked(self, _widget: Gtk.Widget, event: Gdk.EventButton) -> bool:
        if event.button == 1 and not self.is_expanded:
            self.expand_bar()
            return True
        return False

    def _on_key_press(self, _widget: Gtk.Widget, event: Gdk.EventKey) -> bool:
        if event.keyval == Gdk.KEY_Escape and self.is_expanded:
            self.collapse_bar()
            return True
        return False

    def expand_bar(self) -> None:
        if self.is_expanded:
            return
        self.is_expanded = True

        ctx = self.root_box.get_style_context()
        ctx.remove_class("cleo-pill-collapsed")
        ctx.remove_class("cleo-popup-alert")
        ctx.add_class("cleo-panel-expanded")

        self.collapsed_box.hide()
        self.popup_box.hide()
        self.expanded_box.set_no_show_all(False)
        self.expanded_box.show_all()

        # Restaura visibilidade de elementos condicionais
        self.sidebar.update_badges(self.pages)
        self.sidebar.update_now_playing(self.last_media_state)
        if not self.pending_action:
            self.global_action_bar.hide()
            self.chat_page.hide_action()
        else:
            self.global_action_bar.set_no_show_all(False)
            self.global_action_bar.show_all()

        self.set_size_request(self.EXPANDED_W, self.EXPANDED_H)
        self.resize(self.EXPANDED_W, self.EXPANDED_H)

        GtkLayerShell.set_keyboard_mode(self, GtkLayerShell.KeyboardMode.ON_DEMAND)
        self.switch_page(self.current_page_name)
        self.poll_media_now()

        self.character.lift.kick(-1.4)
        self.character.badge_scale.kick(2.0)

    def collapse_bar(self) -> None:
        if not self.is_expanded:
            return
        self.is_expanded = False

        GtkLayerShell.set_keyboard_mode(self, GtkLayerShell.KeyboardMode.NONE)
        self.expanded_box.hide()
        self.character.clear_look()

        if self.pending_action is not None:
            self.is_popup_active = True
            ctx = self.root_box.get_style_context()
            ctx.remove_class("cleo-panel-expanded")
            ctx.add_class("cleo-popup-alert")
            self.popup_box.show_all()
            self.set_size_request(self.POPUP_W, self.POPUP_H)
            self.resize(self.POPUP_W, self.POPUP_H)
        else:
            self._restore_collapsed_pill()
