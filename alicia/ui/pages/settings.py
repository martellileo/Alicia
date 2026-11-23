"""Página Ajustes: motor de IA (Modo Gratuito Groq+LLM7 vs Google Gemini), interface e sincronização."""

from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

from alicia.services.preferences import add_rule, load_rules, remove_rule  # noqa: E402
from alicia.ui.pages.base import Page, card, clear_box, icon, label  # noqa: E402
from alicia.ui.pages.customize import CustomizePage  # noqa: E402

if TYPE_CHECKING:
    from alicia.ui.overlay_bar import AliciaOverlayBar

GEMINI_MODELS = [
    ("auto", "Automático (Rede Neural escolhe Lite / Flash)"),
    ("gemini-3.5-flash-lite", "Gemini 3.5 Flash-Lite (Rápido · Recomendado)"),
    ("gemini-flash-lite-latest", "Gemini Flash-Lite Latest (Estável)"),
    ("gemini-3.5-flash", "Gemini 3.5 Flash (Raciocínio Mais Profundo)"),
]

NVIDIA_MODELS = [
    ("auto", "Automático (Rede Neural escolhe Lightning / Gemma 4 / Super)"),
    ("google/gemma-4-31b-it", "Gemma 4 31B (Equilibrado · PT-BR)"),
    ("nvidia/nemotron-3.5-lightning-30b-a3b", "Nemotron 3.5 Lightning 30B (Ultra Rápido)"),
    ("nvidia/nemotron-3.5-super-vl-120b-a12b", "Nemotron 3.5 Super 120B (Raciocínio Pesado)"),
]


class SettingsPage(Page):
    name = "settings"
    title = "Ajustes"
    nav_icon = "\uf013"
    nav_label = "Ajustes"

    def __init__(self, app: AliciaOverlayBar) -> None:
        super().__init__(app)
        self.set_spacing(8)

        # Sub-abas dentro de Ajustes: Motor de IA & Sistema vs Aparência & Fantasias
        tab_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._tab_buttons: dict[str, Gtk.Button] = {}
        for tid, tlabel in (
            ("general", "Motor de IA & Sistema"),
            ("appearance", "Aparência & Fantasias"),
        ):
            btn = Gtk.Button(label=tlabel)
            btn.connect("clicked", lambda _b, name=tid: self._switch_tab(name))
            self._tab_buttons[tid] = btn
            tab_bar.pack_start(btn, False, False, 0)
        self.pack_start(tab_bar, False, False, 0)

        self.sub_stack = Gtk.Stack()
        self.sub_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.sub_stack.set_transition_duration(120)
        self.pack_start(self.sub_stack, True, True, 0)

        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.get_style_context().add_class("cleo-scroll")
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        content.set_margin_end(6)
        scroll.add(content)
        self.sub_stack.add_named(scroll, "general")

        self.appearance_view = CustomizePage(app)
        self.sub_stack.add_named(self.appearance_view, "appearance")
        self._switch_tab("general")

        llm = self.app.brain.llm

        # --- Card 1: Motor de IA & Provedores (Groq+LLM7 vs Gemini) ---
        ai_card = card(spacing=7)
        ai_head = Gtk.Box(spacing=6)
        ai_head.pack_start(icon("\uf0e7", "accent"), False, False, 0)
        ai_head.pack_start(label("MOTOR DE IA & PROVEDORES", "card-title"), False, False, 0)
        self.active_prov_chip = label(llm.active_provider_summary(), "chip")
        ai_head.pack_end(self.active_prov_chip, False, False, 0)
        ai_card.pack_start(ai_head, False, False, 0)

        mode_row = Gtk.Box(spacing=10)
        mode_row.pack_start(label("Modo de operação da Alicia:", "card-text"), False, False, 0)
        self.mode_combo = Gtk.ComboBoxText()
        self.mode_combo.get_style_context().add_class("player-combo")
        self.mode_combo.append("free", "Modo Gratuito (Groq + NIM + Fallback LLM7)")
        self.mode_combo.append("gemini", "Modo Google Gemini (Gemini + NIM + Fallback)")
        self.mode_combo.append("nvidia", "Modo NVIDIA NIM (NIM + Fallback)")
        self.mode_combo.set_active_id(llm.mode if llm.mode in ("free", "gemini", "nvidia") else "free")
        self.mode_combo.connect("changed", lambda _c: self._save_llm())
        mode_row.pack_end(self.mode_combo, False, False, 0)
        ai_card.pack_start(mode_row, False, False, 0)

        model_row = Gtk.Box(spacing=10)
        model_row.pack_start(label("Modelo Google Gemini:", "card-text"), False, False, 0)
        self.gemini_model_combo = Gtk.ComboBoxText()
        self.gemini_model_combo.get_style_context().add_class("player-combo")
        for mid, mdesc in GEMINI_MODELS:
            self.gemini_model_combo.append(mid, mdesc)
        if not self.gemini_model_combo.set_active_id(llm.gemini_model):
            self.gemini_model_combo.set_active_id("auto")
        self.gemini_model_combo.connect("changed", lambda _c: self._save_llm())
        model_row.pack_end(self.gemini_model_combo, False, False, 0)
        ai_card.pack_start(model_row, False, False, 0)

        # Linha A: exibida quando já existe chave configurada (oculta o valor completo)
        self.key_configured_row = Gtk.Box(spacing=8)
        self.key_configured_row.set_no_show_all(True)
        self.key_configured_row.pack_start(icon("\uf023", "accent"), False, False, 0)
        self.key_status_lbl = label("", "card-text")
        self.key_configured_row.pack_start(self.key_status_lbl, True, True, 0)

        btn_reset_key = Gtk.Button(label="alterar / resetar chave")
        btn_reset_key.get_style_context().add_class("ghost-btn")
        btn_reset_key.connect("clicked", lambda _b: self._reset_gemini_key())
        self.key_configured_row.pack_end(btn_reset_key, False, False, 0)
        ai_card.pack_start(self.key_configured_row, False, False, 0)

        # Linha B: exibida apenas quando não há chave salva (ou após clicar em resetar)
        self.key_input_row = Gtk.Box(spacing=6)
        self.key_input_row.set_no_show_all(True)
        self.gemini_key_entry = Gtk.Entry()
        self.gemini_key_entry.set_visibility(False)
        self.gemini_key_entry.set_placeholder_text("Cole aqui sua GEMINI_API_KEY (Google AI Studio)…")
        self.gemini_key_entry.get_style_context().add_class("cleo-chat-input")
        self.gemini_key_entry.connect("activate", lambda _e: self._save_llm(save_key=True))
        self.key_input_row.pack_start(self.gemini_key_entry, True, True, 0)

        btn_save_ai = Gtk.Button(label="salvar IA")
        btn_save_ai.get_style_context().add_class("popup-btn-confirm")
        btn_save_ai.connect("clicked", lambda _b: self._save_llm(save_key=True))
        self.key_input_row.pack_start(btn_save_ai, False, False, 0)

        btn_get_key = Gtk.Button(label="gerar chave AI Studio")
        btn_get_key.get_style_context().add_class("ghost-btn")
        btn_get_key.connect("clicked", lambda _b: self._open_url("https://aistudio.google.com/apikey"))
        self.key_input_row.pack_start(btn_get_key, False, False, 0)
        ai_card.pack_start(self.key_input_row, False, False, 0)

        # --- NVIDIA NIM ---
        nim_model_row = Gtk.Box(spacing=10)
        nim_model_row.pack_start(label("Modelo NVIDIA NIM:", "card-text"), False, False, 0)
        self.nvidia_model_combo = Gtk.ComboBoxText()
        self.nvidia_model_combo.get_style_context().add_class("player-combo")
        for mid, mdesc in NVIDIA_MODELS:
            self.nvidia_model_combo.append(mid, mdesc)
        if not self.nvidia_model_combo.set_active_id(llm.nvidia_model):
            self.nvidia_model_combo.set_active_id("auto")
        self.nvidia_model_combo.connect("changed", lambda _c: self._save_llm())
        nim_model_row.pack_end(self.nvidia_model_combo, False, False, 0)
        ai_card.pack_start(nim_model_row, False, False, 0)

        self.nim_configured_row = Gtk.Box(spacing=8)
        self.nim_configured_row.set_no_show_all(True)
        self.nim_configured_row.pack_start(icon("\uf023", "accent"), False, False, 0)
        self.nim_status_lbl = label("", "card-text")
        self.nim_configured_row.pack_start(self.nim_status_lbl, True, True, 0)

        btn_reset_nim = Gtk.Button(label="alterar / resetar chave")
        btn_reset_nim.get_style_context().add_class("ghost-btn")
        btn_reset_nim.connect("clicked", lambda _b: self._reset_nvidia_key())
        self.nim_configured_row.pack_end(btn_reset_nim, False, False, 0)
        ai_card.pack_start(self.nim_configured_row, False, False, 0)

        self.nim_input_row = Gtk.Box(spacing=6)
        self.nim_input_row.set_no_show_all(True)
        self.nvidia_key_entry = Gtk.Entry()
        self.nvidia_key_entry.set_visibility(False)
        self.nvidia_key_entry.set_placeholder_text("Cole aqui sua NVIDIA_API_KEY (nvapi-…)…")
        self.nvidia_key_entry.get_style_context().add_class("cleo-chat-input")
        self.nvidia_key_entry.connect("activate", lambda _e: self._save_llm(save_nvidia_key=True))
        self.nim_input_row.pack_start(self.nvidia_key_entry, True, True, 0)

        btn_save_nim = Gtk.Button(label="salvar NIM")
        btn_save_nim.get_style_context().add_class("popup-btn-confirm")
        btn_save_nim.connect("clicked", lambda _b: self._save_llm(save_nvidia_key=True))
        self.nim_input_row.pack_start(btn_save_nim, False, False, 0)

        btn_get_nim = Gtk.Button(label="gerar chave NVIDIA")
        btn_get_nim.get_style_context().add_class("ghost-btn")
        btn_get_nim.connect("clicked", lambda _b: self._open_url("https://build.nvidia.com/explore/discover"))
        self.nim_input_row.pack_start(btn_get_nim, False, False, 0)
        ai_card.pack_start(self.nim_input_row, False, False, 0)

        self._sync_key_visibility()

        content.pack_start(ai_card, False, False, 0)

        # --- Card 2: Interface & Memória ---
        ui_card = card(spacing=7)
        ui_card.pack_start(label("INTERFACE, MEMÓRIA & AGENDA", "card-title"), False, False, 0)

        row_sb = Gtk.Box(spacing=10)
        row_sb.pack_start(icon("\uf0c9", "accent"), False, False, 0)
        row_sb.pack_start(label("Barra lateral compacta (apenas ícones)", "card-text"), True, True, 0)
        btn_sb = Gtk.Button(label="alternar sidebar")
        btn_sb.get_style_context().add_class("ghost-btn")
        btn_sb.connect("clicked", lambda _b: app.sidebar.toggle_compact())
        row_sb.pack_end(btn_sb, False, False, 0)
        ui_card.pack_start(row_sb, False, False, 0)

        row_actions = Gtk.Box(spacing=8)
        row_actions.pack_start(icon("\uf1e0", "accent"), False, False, 0)
        row_actions.pack_start(label("Manutenção rápida:", "card-text"), True, True, 0)

        btn_chat = Gtk.Button(label="limpar chat")
        btn_chat.get_style_context().add_class("ghost-btn")
        btn_chat.connect("clicked", lambda _b: self._clear_chat())
        row_actions.pack_start(btn_chat, False, False, 0)

        btn_kg = Gtk.Button(label="recarregar grafo")
        btn_kg.get_style_context().add_class("ghost-btn")
        btn_kg.connect("clicked", lambda _b: self._reload_graph())
        row_actions.pack_start(btn_kg, False, False, 0)

        btn_cal = Gtk.Button(label="sincronizar agenda")
        btn_cal.get_style_context().add_class("ghost-btn")
        btn_cal.connect("clicked", lambda _b: app.pages["agenda"].reload(force=True))  # type: ignore[attr-defined]
        row_actions.pack_start(btn_cal, False, False, 0)
        ui_card.pack_start(row_actions, False, False, 0)

        self.status_feedback = label("", "muted")
        ui_card.pack_start(self.status_feedback, False, False, 0)
        content.pack_start(ui_card, False, False, 0)

        # --- Card 2.5: Como eu gosto (Regras fixas) ---
        rules_card = card(spacing=6)
        r_head = Gtk.Box(spacing=6)
        r_head.pack_start(icon("\uf046", "accent"), False, False, 0)
        r_head.pack_start(label("COMO EU GOSTO (REGRAS FIXAS)", "card-title"), False, False, 0)
        rules_card.pack_start(r_head, False, False, 0)

        r_in_row = Gtk.Box(spacing=6)
        self.rule_entry = Gtk.Entry()
        self.rule_entry.set_placeholder_text("Ex.: Sempre responda código Python com type hints…")
        self.rule_entry.get_style_context().add_class("cleo-chat-input")
        self.rule_entry.connect("activate", lambda _e: self._add_user_rule())
        r_in_row.pack_start(self.rule_entry, True, True, 0)

        btn_add_rule = Gtk.Button(label="adicionar")
        btn_add_rule.get_style_context().add_class("popup-btn-confirm")
        btn_add_rule.connect("clicked", lambda _b: self._add_user_rule())
        r_in_row.pack_start(btn_add_rule, False, False, 0)
        rules_card.pack_start(r_in_row, False, False, 0)

        self.rules_list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        rules_card.pack_start(self.rules_list_box, False, False, 0)
        self._refresh_rules_ui()
        content.pack_start(rules_card, False, False, 0)

        # --- Card 3: Sobre ---
        about = card(spacing=3)
        about.pack_start(label("SOBRE A ALICIA", "card-title"), False, False, 0)
        about.pack_start(
            label(
                "• Rede Neural Artificial Híbrida: 156 neurônios (48→64→32→12) + Grafo de Conhecimento 2D\n"
                "• Provedores de IA: Google Gemini (AI Studio) ou Modo Gratuito (Groq + Fallback LLM7)",
                "muted",
                wrap=True,
            ),
            False,
            False,
            0,
        )
        content.pack_start(about, False, False, 0)

    def get_subtitle(self) -> str:
        llm = self.app.brain.llm
        return f"Motor ativo: {llm.active_provider_summary()}  ·  Última resposta: {llm.last_provider_used}"

    def _switch_tab(self, tab_name: str) -> None:
        self.sub_stack.set_visible_child_name(tab_name)
        for tid, btn in self._tab_buttons.items():
            ctx = btn.get_style_context()
            if tid == tab_name:
                ctx.remove_class("ghost-btn")
                ctx.add_class("popup-btn-confirm")
            else:
                ctx.remove_class("popup-btn-confirm")
                ctx.add_class("ghost-btn")
        if tab_name == "appearance":
            self.appearance_view.on_show()

    def on_show(self) -> None:
        super().on_show()
        self.active_prov_chip.set_text(self.app.brain.llm.active_provider_summary())
        self._sync_key_visibility()
        if self.sub_stack.get_visible_child_name() == "appearance":
            self.appearance_view.on_show()

    def tick(self, dt: float, frame: int) -> None:
        if self.sub_stack.get_visible_child_name() == "appearance":
            self.appearance_view.tick(dt, frame)

    @staticmethod
    def _sync_key_row(
        key: str,
        provider_name: str,
        status_lbl: Gtk.Label,
        entry: Gtk.Entry,
        cfg_row: Gtk.Box,
        in_row: Gtk.Box,
    ) -> None:
        if key:
            suffix = key[-4:] if len(key) >= 4 else "****"
            status_lbl.set_text(f"Chave {provider_name} salva com segurança (••••{suffix})")
            entry.set_text("")
            in_row.hide()
            cfg_row.set_no_show_all(False)
            cfg_row.show_all()
            cfg_row.set_no_show_all(True)
        else:
            cfg_row.hide()
            in_row.set_no_show_all(False)
            in_row.show_all()
            in_row.set_no_show_all(True)

    def _sync_key_visibility(self) -> None:
        llm = self.app.brain.llm
        self._sync_key_row(
            llm.gemini_key,
            "Google Gemini",
            self.key_status_lbl,
            self.gemini_key_entry,
            self.key_configured_row,
            self.key_input_row,
        )
        self._sync_key_row(
            llm.nvidia_key,
            "NVIDIA NIM",
            self.nim_status_lbl,
            self.nvidia_key_entry,
            self.nim_configured_row,
            self.nim_input_row,
        )

    def _reset_gemini_key(self) -> None:
        llm = self.app.brain.llm
        mode = self.mode_combo.get_active_id() or "free"
        model = self.gemini_model_combo.get_active_id() or "auto"
        llm.save_llm_settings(mode=mode, gemini_key="", gemini_model=model)
        self.gemini_key_entry.set_text("")
        self._sync_key_visibility()
        self.active_prov_chip.set_text(llm.active_provider_summary())
        self.app.refresh_badges()
        self.status_feedback.set_text("Chave Gemini removida. Cole uma nova chave quando quiser.")
        self.gemini_key_entry.grab_focus()

    def _reset_nvidia_key(self) -> None:
        llm = self.app.brain.llm
        mode = self.mode_combo.get_active_id() or "free"
        n_model = self.nvidia_model_combo.get_active_id() or "auto"
        llm.save_llm_settings(mode=mode, nvidia_key="", nvidia_model=n_model)
        self.nvidia_key_entry.set_text("")
        self._sync_key_visibility()
        self.active_prov_chip.set_text(llm.active_provider_summary())
        self.app.refresh_badges()
        self.status_feedback.set_text("Chave NVIDIA NIM removida. Cole uma nova chave quando quiser.")
        self.nvidia_key_entry.grab_focus()

    def _save_llm(self, save_key: bool = False, save_nvidia_key: bool = False) -> None:
        llm = self.app.brain.llm
        mode = self.mode_combo.get_active_id() or "free"
        model = self.gemini_model_combo.get_active_id() or "auto"
        n_model = self.nvidia_model_combo.get_active_id() or "auto"
        new_gem_key: str | None = None
        new_nim_key: str | None = None
        if save_key:
            typed = self.gemini_key_entry.get_text().strip()
            if typed:
                new_gem_key = typed
        if save_nvidia_key:
            typed = self.nvidia_key_entry.get_text().strip()
            if typed:
                new_nim_key = typed
        llm.save_llm_settings(
            mode=mode,
            gemini_key=new_gem_key,
            gemini_model=model,
            nvidia_key=new_nim_key,
            nvidia_model=n_model,
        )
        self._sync_key_visibility()
        self.active_prov_chip.set_text(llm.active_provider_summary())
        self.app.refresh_badges()
        if mode == "gemini" and not llm.gemini_key:
            self.status_feedback.set_text(
                "⚠ Modo Gemini selecionado: cole sua GEMINI_API_KEY (clique em 'gerar chave AI Studio')."
            )
        elif mode == "nvidia" and not llm.nvidia_key:
            self.status_feedback.set_text(
                "⚠ Modo NVIDIA NIM selecionado: cole sua NVIDIA_API_KEY (clique em 'gerar chave NVIDIA')."
            )
        else:
            self.status_feedback.set_text(f"✓ Configuração salva! Motor ativo: {llm.active_provider_summary()}.")

    @staticmethod
    def _open_url(url: str) -> None:
        subprocess.Popen(
            ["xdg-open", url],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )

    def _clear_chat(self) -> None:
        chat_page = self.app.pages.get("chat")
        if chat_page is not None:
            clear_box(chat_page.messages_box)  # type: ignore[attr-defined]
            chat_page.message_count = 0  # type: ignore[attr-defined]
            chat_page.add_bubble("Conversa limpa! Como posso te ajudar agora, Léo?", is_user=False)  # type: ignore[attr-defined]
        self.status_feedback.set_text("✓ Histórico visual da conversa limpo.")

    def _reload_graph(self) -> None:
        self.app.brain.llm.graph.load()
        mem_page = self.app.pages.get("memory")
        if mem_page is not None:
            mem_page.refresh()  # type: ignore[attr-defined]
        self.app.refresh_badges()
        kg = self.app.brain.llm.graph
        self.status_feedback.set_text(f"✓ Grafo recarregado: {len(kg.nodes)} nós e {len(kg.edges)} conexões.")

    def _refresh_rules_ui(self) -> None:
        clear_box(self.rules_list_box)
        rules = load_rules()
        if not rules:
            self.rules_list_box.pack_start(label("Nenhuma regra fixa ainda.", "muted"), False, False, 0)
        else:
            for idx, rule in enumerate(rules):
                row = Gtk.Box(spacing=6)
                row.get_style_context().add_class("agenda-row")
                row.pack_start(label(f"• {rule}", "card-text", wrap=True), True, True, 0)
                btn_del = Gtk.Button(label="×")
                btn_del.get_style_context().add_class("ghost-btn")
                btn_del.connect("clicked", lambda _b, i=idx: self._remove_user_rule(i))
                row.pack_end(btn_del, False, False, 0)
                self.rules_list_box.pack_start(row, False, False, 0)
        self.rules_list_box.show_all()

    def _add_user_rule(self) -> None:
        txt = self.rule_entry.get_text().strip()
        if not txt:
            return
        self.rule_entry.set_text("")
        add_rule(txt)
        self._refresh_rules_ui()
        self.status_feedback.set_text("✓ Regra salva! A Alicia já vai seguir nas próximas respostas.")

    def _remove_user_rule(self, idx: int) -> None:
        remove_rule(idx)
        self._refresh_rules_ui()
