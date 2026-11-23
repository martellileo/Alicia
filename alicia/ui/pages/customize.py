"""Página Personalizar: fantasias (moletons/capuzes), cores do corpo, selo e acessórios da Alicia."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

from alicia.ui.avatar import AvatarWidget  # noqa: E402
from alicia.ui.customization import (  # noqa: E402
    BADGE_COLORS,
    BODY_THEMES,
    COSTUMES,
    AppearanceConfig,
    save_appearance,
)
from alicia.ui.pages.base import Page, card, icon, label  # noqa: E402

if TYPE_CHECKING:
    from alicia.ui.overlay_bar import AliciaOverlayBar


class CustomizePage(Page):
    name = "customize"
    title = "Personalizar"
    nav_icon = "\uf1fc"
    nav_label = "Personalizar"

    def __init__(self, app: AliciaOverlayBar) -> None:
        super().__init__(app)
        self.set_spacing(10)
        self._syncing = False

        root = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self.pack_start(root, True, True, 0)

        # --- Coluna Esquerda: Preview Vivo ---
        preview_card = card(spacing=8)
        preview_card.set_size_request(210, -1)

        head = Gtk.Box(spacing=6)
        head.pack_start(icon("\uf1fc", "accent"), False, False, 0)
        head.pack_start(label("PREVIEW AO VIVO", "card-title"), False, False, 0)
        preview_card.pack_start(head, False, False, 0)

        self.preview_avatar = AvatarWidget(app, compact=False, show_badge=True)
        self.preview_avatar.set_size_request(186, 130)
        preview_card.pack_start(self.preview_avatar, False, False, 2)

        self.active_costume_lbl = label("", "card-value", wrap=True)
        self.active_costume_lbl.set_xalign(0.5)
        self.active_desc_lbl = label("", "muted", wrap=True, max_chars=24)
        self.active_desc_lbl.set_xalign(0.5)
        preview_card.pack_start(self.active_costume_lbl, False, False, 0)
        preview_card.pack_start(self.active_desc_lbl, False, False, 0)

        preview_card.pack_start(Gtk.Box(), True, True, 0)

        btn_cuddle = Gtk.Button(label="testar reação (carinho)")
        btn_cuddle.get_style_context().add_class("ghost-btn")
        btn_cuddle.connect("clicked", lambda _b: self.app.apply_stimulus(1.0, "cuddle"))
        preview_card.pack_start(btn_cuddle, False, False, 0)

        sim_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        for st_id, st_lbl in (("hot", "calor 🔥"), ("cold", "frio ❄️"), ("normal", "normal")):
            b_st = Gtk.Button(label=st_lbl)
            b_st.get_style_context().add_class("ghost-btn")
            b_st.connect("clicked", lambda _b, s=st_id: self._simulate_thermal(s))
            sim_row.pack_start(b_st, True, True, 0)
        preview_card.pack_start(sim_row, False, False, 0)

        btn_reset = Gtk.Button(label="voltar ao clássico")
        btn_reset.get_style_context().add_class("ghost-btn")
        btn_reset.connect("clicked", lambda _b: self._reset_default())
        preview_card.pack_start(btn_reset, False, False, 0)

        root.pack_start(preview_card, False, False, 0)

        # --- Coluna Direita: Opções de Personalização ---
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_propagate_natural_width(False)
        scroll.set_propagate_natural_height(False)
        scroll.get_style_context().add_class("cleo-scroll")
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        right.set_margin_end(6)
        scroll.add(right)
        root.pack_start(scroll, True, True, 0)

        # Card 1: Fantasias / Moletons
        costume_card = card(spacing=7)
        c_head = Gtk.Box(spacing=6)
        c_head.pack_start(icon("\uf553", "accent"), False, False, 0)
        c_head.pack_start(label("FANTASIAS & MOLETONS", "card-title"), False, False, 0)
        costume_card.pack_start(c_head, False, False, 0)

        self._costume_buttons: dict[str, Gtk.Button] = {}
        for spec in COSTUMES.values():
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            row.get_style_context().add_class("agenda-row")

            info_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            title_row = Gtk.Box(spacing=6)
            title_row.pack_start(label(spec.name, "card-text"), False, False, 0)
            title_row.pack_start(label(spec.tag, "chip"), False, False, 0)
            info_col.pack_start(title_row, False, False, 0)
            info_col.pack_start(label(spec.description, "muted", wrap=True, max_chars=34), False, False, 0)
            row.pack_start(info_col, True, True, 0)

            btn = Gtk.Button(label="usar")
            btn.set_valign(Gtk.Align.CENTER)
            btn.connect("clicked", lambda _b, cid=spec.id: self._select_costume(cid))
            self._costume_buttons[spec.id] = btn
            row.pack_end(btn, False, False, 0)

            costume_card.pack_start(row, False, False, 0)

        right.pack_start(costume_card, False, False, 0)

        # Card 2: Cores & Estilo
        color_card = card(spacing=7)
        col_head = Gtk.Box(spacing=6)
        col_head.pack_start(icon("\uf53f", "accent"), False, False, 0)
        col_head.pack_start(label("CORES & SELO", "card-title"), False, False, 0)
        color_card.pack_start(col_head, False, False, 0)

        body_row = Gtk.Box(spacing=10)
        body_row.pack_start(label("Cor do corpo:", "card-text"), False, False, 0)
        self.body_combo = Gtk.ComboBoxText()
        self.body_combo.get_style_context().add_class("player-combo")
        for tid, (tname, _) in BODY_THEMES.items():
            self.body_combo.append(tid, tname)
        self.body_combo.connect("changed", lambda _c: self._on_controls_changed())
        body_row.pack_end(self.body_combo, False, False, 0)
        color_card.pack_start(body_row, False, False, 0)

        badge_row = Gtk.Box(spacing=10)
        badge_row.pack_start(label("Cor do selo de status:", "card-text"), False, False, 0)
        self.badge_combo = Gtk.ComboBoxText()
        self.badge_combo.get_style_context().add_class("player-combo")
        for bid, (bname, _) in BADGE_COLORS.items():
            self.badge_combo.append(bid, bname)
        self.badge_combo.connect("changed", lambda _c: self._on_controls_changed())
        badge_row.pack_end(self.badge_combo, False, False, 0)
        color_card.pack_start(badge_row, False, False, 0)

        right.pack_start(color_card, False, False, 0)

        # Card 3: Acessórios & Detalhes
        acc_card = card(spacing=6)
        a_head = Gtk.Box(spacing=6)
        a_head.pack_start(icon("\uf005", "accent"), False, False, 0)
        a_head.pack_start(label("ACESSÓRIOS & DETALHES", "card-title"), False, False, 0)
        acc_card.pack_start(a_head, False, False, 0)

        self.chk_glasses = Gtk.CheckButton(label="Óculos redondos estilosos")
        self.chk_glasses.get_style_context().add_class("task-check")
        self.chk_glasses.connect("toggled", lambda _c: self._on_controls_changed())
        acc_card.pack_start(self.chk_glasses, False, False, 0)

        self.chk_blush = Gtk.CheckButton(label="Bochechas sempre coradas")
        self.chk_blush.get_style_context().add_class("task-check")
        self.chk_blush.connect("toggled", lambda _c: self._on_controls_changed())
        acc_card.pack_start(self.chk_blush, False, False, 0)

        self.chk_sparkles = Gtk.CheckButton(label="Brilhos mágicos flutuantes")
        self.chk_sparkles.get_style_context().add_class("task-check")
        self.chk_sparkles.connect("toggled", lambda _c: self._on_controls_changed())
        acc_card.pack_start(self.chk_sparkles, False, False, 0)

        right.pack_start(acc_card, False, False, 0)

        self._sync_from_config()

    def _sync_from_config(self) -> None:
        self._syncing = True
        try:
            cfg = self.app.character.appearance
            spec = COSTUMES.get(cfg.costume, COSTUMES["none"])
            self.active_costume_lbl.set_text(spec.name)
            self.active_desc_lbl.set_text(spec.description)

            for cid, btn in self._costume_buttons.items():
                ctx = btn.get_style_context()
                if cid == cfg.costume:
                    btn.set_label("equipado")
                    ctx.remove_class("ghost-btn")
                    ctx.add_class("popup-btn-confirm")
                else:
                    btn.set_label("usar")
                    ctx.remove_class("popup-btn-confirm")
                    ctx.add_class("ghost-btn")

            self.body_combo.set_active_id(cfg.body_theme)
            self.badge_combo.set_active_id(cfg.badge_color)
            self.chk_glasses.set_active(cfg.glasses)
            self.chk_blush.set_active(cfg.always_blush)
            self.chk_sparkles.set_active(cfg.sparkles)
        finally:
            self._syncing = False

    def _select_costume(self, costume_id: str) -> None:
        self.app.character.appearance.costume = costume_id
        self._persist_and_redraw(kick=True)

    def _on_controls_changed(self) -> None:
        if self._syncing:
            return
        cfg = self.app.character.appearance
        cfg.body_theme = self.body_combo.get_active_id() or "marshmallow"
        cfg.badge_color = self.badge_combo.get_active_id() or "auto"
        cfg.glasses = self.chk_glasses.get_active()
        cfg.always_blush = self.chk_blush.get_active()
        cfg.sparkles = self.chk_sparkles.get_active()
        self._persist_and_redraw(kick=False)

    def _reset_default(self) -> None:
        self.app.character.appearance = AppearanceConfig(costume="none")
        self._persist_and_redraw(kick=True)

    def _simulate_thermal(self, state: str) -> None:
        ch = self.app.character
        ch.thermal_state = state
        ch.thermal_override_until = (time.monotonic() + 15.0) if state != "normal" else 0.0
        self.preview_avatar.queue_draw()
        self.app.home_page.hero_avatar.queue_draw()

    def _persist_and_redraw(self, kick: bool = False) -> None:
        save_appearance(self.app.character.appearance)
        self._sync_from_config()
        if kick:
            self.app.character.lift.kick(-1.2)
            self.app.character.squash.kick(0.9)
        self.preview_avatar.queue_draw()
        self.app.sidebar.avatar.queue_draw()
        self.app.home_page.hero_avatar.queue_draw()
        self.app.pill_area.queue_draw()

    def on_show(self) -> None:
        self._sync_from_config()
        self.preview_avatar.queue_draw()

    def tick(self, dt: float, frame: int) -> None:
        self.preview_avatar.queue_draw()
