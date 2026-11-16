"""Página Ajustes: motor de IA (Modo Gratuito Groq+LLM7 vs Google Gemini), interface e sincronização."""

from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

from alicia.ui.pages.base import Page, card, clear_box, icon, label  # noqa: E402

if TYPE_CHECKING:
    from alicia.ui.overlay_bar import AliciaOverlayBar

GEMINI_MODELS = [
    ("auto", "Automático (Rede Neural escolhe Lite / Flash)"),
    ("gemini-3.5-flash-lite", "Gemini 3.5 Flash-Lite (Rápido · Recomendado)"),
    ("gemini-flash-lite-latest", "Gemini Flash-Lite Latest (Estável)"),
    ("gemini-3.5-flash", "Gemini 3.5 Flash (Raciocínio Mais Profundo)"),
]


class SettingsPage(Page):
    name = "settings"
    title = "Ajustes"
    nav_icon = "\uf013"
    nav_label = "Ajustes"

    def __init__(self, app: AliciaOverlayBar) -> None:
        super().__init__(app)
        self.set_spacing(8)

        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.get_style_context().add_class("cleo-scroll")
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        content.set_margin_end(6)
        scroll.add(content)
        self.pack_start(scroll, True, True, 0)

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
        self.mode_combo.append("free", "Modo Gratuito (Groq + Fallback LLM7)")
        self.mode_combo.append("gemini", "Modo Google Gemini (Gemini API + Fallback)")
        self.mode_combo.set_active_id(llm.mode if llm.mode in ("free", "gemini") else "free")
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

        key_row = Gtk.Box(spacing=6)
        self.gemini_key_entry = Gtk.Entry()
        self.gemini_key_entry.set_visibility(False)
        self.gemini_key_entry.set_placeholder_text("Cole aqui sua GEMINI_API_KEY (Google AI Studio)…")
        self.gemini_key_entry.set_text(llm.gemini_key)
        self.gemini_key_entry.get_style_context().add_class("cleo-chat-input")
        self.gemini_key_entry.connect("activate", lambda _e: self._save_llm())
        key_row.pack_start(self.gemini_key_entry, True, True, 0)

        btn_eye = Gtk.Button(label="👁")
        btn_eye.set_tooltip_text("Mostrar/ocultar chave")
        btn_eye.get_style_context().add_class("ghost-btn")
        btn_eye.connect(
            "clicked",
            lambda _b: self.gemini_key_entry.set_visibility(not self.gemini_key_entry.get_visibility()),
        )
        key_row.pack_start(btn_eye, False, False, 0)

        btn_save_ai = Gtk.Button(label="salvar IA")
        btn_save_ai.get_style_context().add_class("popup-btn-confirm")
        btn_save_ai.connect("clicked", lambda _b: self._save_llm())
        key_row.pack_start(btn_save_ai, False, False, 0)

        btn_get_key = Gtk.Button(label="gerar chave AI Studio")
        btn_get_key.get_style_context().add_class("ghost-btn")
        btn_get_key.connect("clicked", lambda _b: self._open_ai_studio())
        key_row.pack_start(btn_get_key, False, False, 0)
        ai_card.pack_start(key_row, False, False, 0)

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

    def on_show(self) -> None:
        super().on_show()
        self.active_prov_chip.set_text(self.app.brain.llm.active_provider_summary())

    def _save_llm(self) -> None:
        llm = self.app.brain.llm
        mode = self.mode_combo.get_active_id() or "free"
        model = self.gemini_model_combo.get_active_id() or "auto"
        key = self.gemini_key_entry.get_text().strip()
        llm.save_llm_settings(mode=mode, gemini_key=key, gemini_model=model)
        self.active_prov_chip.set_text(llm.active_provider_summary())
        self.app.refresh_badges()
        if mode == "gemini" and not key:
            self.status_feedback.set_text(
                "⚠ Modo Gemini selecionado: cole sua GEMINI_API_KEY (clique em 'gerar chave AI Studio'). Enquanto estiver vazio, o fallback Groq+LLM7 será usado."
            )
        else:
            self.status_feedback.set_text(f"✓ Configuração salva! Motor ativo: {llm.active_provider_summary()}.")

    @staticmethod
    def _open_ai_studio() -> None:
        subprocess.Popen(
            ["xdg-open", "https://aistudio.google.com/apikey"],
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
