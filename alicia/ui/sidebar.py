"""
Barra lateral de navegação da Alicia (inspirada em painéis horizontais modernos,
mas com a identidade da Alicia: mini-marshmallow animada, barra de dopamina,
contadores dinâmicos e modo compacto).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

from alicia.ui.avatar import AvatarWidget  # noqa: E402
from alicia.ui.pages.base import Page, clickable, icon, label, run_async  # noqa: E402

if TYPE_CHECKING:
    from alicia.ui.overlay_bar import AliciaOverlayBar


class Sidebar(Gtk.Box):
    FULL_W = 178
    COMPACT_W = 56

    def __init__(self, app: AliciaOverlayBar, pages: list[Page]) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.app = app
        self.compact = False
        self.set_size_request(self.FULL_W, -1)
        self.get_style_context().add_class("sidebar")

        # --- Topo: Mini-Alicia animada + Nome + Barra de Dopamina ---
        self.profile_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.avatar = AvatarWidget(app, compact=True, show_badge=False)
        self.avatar.set_size_request(42, 38)
        self.profile_row.pack_start(self.avatar, False, False, 0)

        self.profile_meta = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.profile_meta.set_valign(Gtk.Align.CENTER)
        name_row = Gtk.Box(spacing=6)
        name_row.pack_start(label("Alicia", "sb-name"), False, False, 0)
        name_row.pack_start(label("● ativa", "sb-status"), False, False, 0)
        self.profile_meta.pack_start(name_row, False, False, 0)

        dop_row = Gtk.Box(spacing=6)
        self.dop_lbl = label("Dop 70%", "sb-dop-label")
        dop_row.pack_start(self.dop_lbl, False, False, 0)
        self.dop_bar = Gtk.ProgressBar()
        self.dop_bar.get_style_context().add_class("sb-dop")
        self.dop_bar.set_valign(Gtk.Align.CENTER)
        dop_row.pack_start(self.dop_bar, True, True, 0)
        self.profile_meta.pack_start(dop_row, False, False, 0)

        self.profile_row.pack_start(self.profile_meta, True, True, 0)
        self.pack_start(self.profile_row, False, False, 4)

        # --- Lista de Navegação ---
        self.nav_buttons: dict[str, Gtk.Button] = {}
        self.nav_labels: dict[str, Gtk.Label] = {}
        self.nav_badges: dict[str, Gtk.Label] = {}

        main_pages = [p for p in pages if p.name != "settings"]
        settings_page = next((p for p in pages if p.name == "settings"), None)

        for p in main_pages:
            btn = self._build_nav_button(p)
            self.pack_start(btn, False, False, 0)

        # Espaçador flexível
        self.pack_start(Gtk.Box(), True, True, 0)

        # --- Mini Card "Tocando Agora" na Sidebar ---
        self.np_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.np_box.get_style_context().add_class("sb-now-playing")
        self.np_box.set_no_show_all(True)
        self.np_icon = icon("\uf001", "accent")
        self.np_box.pack_start(self.np_icon, False, False, 0)

        self.np_text_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.np_title = label("", "card-text", ellipsize=True, max_chars=13)
        self.np_artist = label("", "muted", ellipsize=True, max_chars=14)
        self.np_text_col.pack_start(self.np_title, False, False, 0)
        self.np_text_col.pack_start(self.np_artist, False, False, 0)
        self.np_box.pack_start(self.np_text_col, True, True, 0)

        self.np_play_btn = Gtk.Button()
        self.np_play_ic = icon("\uf04b")
        self.np_play_btn.add(self.np_play_ic)
        self.np_play_btn.get_style_context().add_class("icon-btn")
        self.np_play_btn.connect(
            "clicked", lambda _b: run_async(self.app.media.play_pause, lambda _r: self.app.poll_media_now(250))
        )
        self.np_box.pack_end(self.np_play_btn, False, False, 0)

        np_wrap = clickable(self.np_box, lambda: self.app.switch_page("music"))
        self.pack_start(np_wrap, False, False, 2)

        # --- Botão Ajustes no rodapé ---
        if settings_page is not None:
            btn_set = self._build_nav_button(settings_page)
            self.pack_start(btn_set, False, False, 0)

        self.update_brain()

    def _build_nav_button(self, page: Page) -> Gtk.Button:
        btn = Gtk.Button()
        btn.get_style_context().add_class("nav-item")
        btn.set_tooltip_text(page.nav_label)

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        ind = Gtk.Box()
        ind.get_style_context().add_class("nav-indicator")
        ind.set_size_request(3, 14)
        ind.set_valign(Gtk.Align.CENTER)
        row.pack_start(ind, False, False, 0)

        ic = icon(page.nav_icon, "nav-icon")
        ic.set_width_chars(2)
        row.pack_start(ic, False, False, 0)

        lbl = label(page.nav_label, "nav-label", ellipsize=True)
        row.pack_start(lbl, True, True, 0)

        bdg = label("", "nav-badge")
        bdg.set_no_show_all(True)
        row.pack_end(bdg, False, False, 0)

        btn.add(row)
        btn.connect("clicked", lambda _b, name=page.name: self.app.switch_page(name))

        self.nav_buttons[page.name] = btn
        self.nav_labels[page.name] = lbl
        self.nav_badges[page.name] = bdg
        return btn

    def set_active(self, page_name: str) -> None:
        for name, btn in self.nav_buttons.items():
            ctx = btn.get_style_context()
            if name == page_name:
                ctx.add_class("nav-item-active")
            else:
                ctx.remove_class("nav-item-active")

    def update_brain(self) -> None:
        dop = self.app.brain.dopamine_level
        self.dop_lbl.set_text(f"Dop {int(dop * 100)}%")
        self.dop_bar.set_fraction(max(0.0, min(1.0, dop)))

    def update_badges(self, pages: dict[str, Page]) -> None:
        for name, bdg in self.nav_badges.items():
            p = pages.get(name)
            val = p.badge() if p else ""
            if val and not self.compact:
                bdg.set_text(val)
                bdg.set_no_show_all(False)
                bdg.show()
            else:
                bdg.hide()

    def update_now_playing(self, state: dict[str, Any] | None) -> None:
        if not state or self.compact:
            self.np_box.hide()
            return
        self.np_title.set_text(state["title"])
        self.np_artist.set_text(state["artist"] or state["player"])
        self.np_play_ic.set_text("\uf04c" if state["status"] == "Playing" else "\uf04b")
        self.np_box.set_no_show_all(False)
        self.np_box.show_all()

    def toggle_compact(self) -> None:
        self.compact = not self.compact
        if self.compact:
            self.set_size_request(self.COMPACT_W, -1)
            self.profile_meta.hide()
            self.np_box.hide()
            for lbl in self.nav_labels.values():
                lbl.hide()
            for bdg in self.nav_badges.values():
                bdg.hide()
        else:
            self.set_size_request(self.FULL_W, -1)
            self.profile_meta.show_all()
            for lbl in self.nav_labels.values():
                lbl.show()
            self.update_badges(self.app.pages)
            self.update_now_playing(self.app.last_media_state)

    def tick(self) -> None:
        self.avatar.queue_draw()
